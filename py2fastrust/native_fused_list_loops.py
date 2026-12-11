"""Element-wise bitwise update loops over shared int lists run as one pass.

``for w in range(start, stop): a[w] ^= b[w]`` (also ``|=`` and ``&=``) reads
and writes one element per iteration through checked index, borrow and
binding steps. When every index of the range is a valid non-negative index of
both lists, the iterations before the last one are equivalent to a plain
slice loop: no element access fails, bitwise operators on fixed-width ints
cannot overflow, and an aliased ``a is b`` reads each element before writing
it, as the source does. The ordinary loop then runs the final iteration, so
the loop variable, the loop-edge bindings and every error path are those of
the unfused loop. Any other range, list length or borrow state runs the
ordinary loop unchanged.
"""
import ast
import re

_OPERATORS = {ast.BitXor: '^', ast.BitOr: '|', ast.BitAnd: '&'}


def _shared_int_list(g, name, environment):
    from .native import _Binding, _MaybeInfo
    from .native_types import SharedListType
    binding = environment.get(name)
    if not isinstance(binding, _Binding) or isinstance(binding.info, _MaybeInfo):return None
    if not isinstance(binding.kind, SharedListType) or binding.kind.element != 'int':return None
    return binding.slot


def _plan(g, node, environment):
    if not g.bits or node.orelse or len(node.body) != 1 or not isinstance(node.target, ast.Name):return None
    call = node.iter
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and 1 <= len(call.args) <= 2 and not call.keywords):return None
    if any(isinstance(argument, ast.Starred) for argument in call.args):return None
    from .references import BuiltinIdentity, callable_reference
    if callable_reference(g, call.func, environment) != BuiltinIdentity('range'):return None
    statement = node.body[0]
    if not (isinstance(statement, ast.AugAssign) and type(statement.op) in _OPERATORS):return None
    target, value, index = statement.target, statement.value, node.target.id
    for access in (target, value):
        if not (isinstance(access, ast.Subscript) and isinstance(access.value, ast.Name)
                and isinstance(access.slice, ast.Name) and access.slice.id == index):return None
    if index in {target.value.id, value.value.id}:return None
    left = _shared_int_list(g, target.value.id, environment)
    right = _shared_int_list(g, value.value.id, environment)
    if left is None or right is None:return None
    return left, right, _OPERATORS[type(statement.op)]


def fuse(g, node, environment, lowered):
    """Return ``lowered`` with its range iterator advanced past a fused prefix."""
    plan = _plan(g, node, environment)
    if plan is None or lowered is None:return lowered
    code, joined = lowered
    headers = re.findall(r"\bfor (\w+) in (\w+) \{", code)
    if len(headers) != 1:return lowered
    iterator = headers[0][1]
    alias = re.search(r"\blet " + iterator + r" = (\w+);", code)
    if alias is None or not re.search(r"\blet " + alias[1] + r" = \(\w+\.\.\w+\);", code):return lowered
    left, right, operator = plan
    r, a, b, s, last, x, y, p, q = (g.temporary() for _ in range(9))
    fused = (f"{{let mut {r}={iterator};let {a}=&{left};let {b}=&{right};"
             f"if {r}.start>=0&&{r}.start.checked_add(1).is_some_and(|next|{r}.end>next){{"
             f"let {s}={r}.start as usize;let {last}=({r}.end-1) as usize;"
             f"if std::rc::Rc::ptr_eq({a},{b}){{if let Ok(mut {x})={a}.try_borrow_mut(){{if {last}<{x}.len(){{"
             f"for {p} in {x}[{s}..{last}].iter_mut(){{*{p}=*{p}{operator}*{p};}}{r}.start={last} as NativeInt;}}}}}}"
             f"else if let (Ok(mut {x}),Ok({y}))=({a}.try_borrow_mut(),{b}.try_borrow()){{if {last}<{x}.len()&&{last}<{y}.len(){{"
             f"for ({p},{q}) in {x}[{s}..{last}].iter_mut().zip({y}[{s}..{last}].iter()){{*{p}=*{p}{operator}*{q};}}"
             f"{r}.start={last} as NativeInt;}}}}}}{r}}}")
    code = code.replace(f"for {headers[0][0]} in {iterator} {{", f"for {headers[0][0]} in {fused} {{", 1)
    return code, joined


def product_sum_prefix(g, node, stream, entry, header, remaining):
    """Accumulate the checked prefix of a typed list dot product."""
    from .native import _Binding
    from .native_types import ListType

    if (g.bits not in {64, 128} or node.orelse or len(node.body) != 1
            or not isinstance(node.target, ast.Name) or stream.binding_checks):
        return ""
    call = node.iter
    if (stream.range_capture is None or stream.iterator is None
            or not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name)
            or not 1 <= len(call.args) <= 2 or call.keywords
            or any(isinstance(arg, ast.Starred) for arg in call.args)):
        return ""
    from .references import BuiltinIdentity, callable_reference
    if callable_reference(g, call.func, entry) != BuiltinIdentity('range'):
        return ""

    statement = node.body[0]
    if (not isinstance(statement, ast.AugAssign) or not isinstance(statement.op, ast.Add)
            or not isinstance(statement.target, ast.Name) or not isinstance(statement.value, ast.BinOp)
            or not isinstance(statement.value.op, ast.Mult)):
        return ""
    name, index = statement.target.id, node.target.id
    carrier = header.get(name)
    if (name == index or remaining is None or not isinstance(carrier, _Binding) or carrier.kind != 'int'
            or remaining.get(name) != carrier):
        return ""
    bindings = []
    for access in (statement.value.left, statement.value.right):
        if (not isinstance(access, ast.Subscript) or not isinstance(access.value, ast.Name)
                or access.value.id in {name, index} or not isinstance(access.slice, ast.Name)
                or access.slice.id != index):
            return ""
        binding = header.get(access.value.id)
        shared = _shared_int_list(g, access.value.id, header)
        if shared is not None:
            bindings.append((shared, True))
        elif (isinstance(binding, _Binding) and
              (binding.kind == 'list_int' or binding.kind == ListType('int'))):
            bindings.append((binding.slot, False))
        else:
            return ""

    cursor = stream.iterator
    window, start, last, left, right, a, b, x, y = (g.temporary() for _ in range(9))
    setup = []
    spans = []
    for (slot, shared), borrow in zip(bindings, (left, right)):
        if shared:
            setup.append(f'let {borrow}={slot}.try_borrow().ok()?;')
        else:
            setup.append(f'let {borrow}=&{slot};')
        spans.append(f'{borrow}.get({start}..={last})?.split_last()?.1')
    # The ordinary loop runs the last iteration and transfers its live bindings.
    # A rejected guard runs the whole original loop, including partial updates.
    total = carrier.slot
    return (
        f'let {cursor}={{let mut {window}={cursor};'
        f'if let Some(({last},{x}))=(||->Option<(NativeInt,NativeInt)>{{'
        f'let {start}=usize::try_from({window}.start).ok()?;'
        f'let {last}={window}.end.checked_sub(1)?;'
        f'let {last}=usize::try_from({last}).ok()?;'
        f'if {start}>={last}{{return None;}}'
        f'{"".join(setup)}let ({a},{b})=({spans[0]},{spans[1]});'
        f'let {x}={a}.iter().zip({b}).fold({total},|{x},(&{a},&{y})|'
        f'{x}.wrapping_add({a}.wrapping_mul({y})));'
        f'Some(({last} as NativeInt,{x}))}})(){{{window}.start={last};{total}={x};}}'
        f'{window}}};'
    )


def _span_scalar(g, value, index, environment):
    from .native import _Binding
    if isinstance(value, ast.Constant) and type(value.value) is int:
        return g.literal(value.value)
    if isinstance(value, ast.Name) and value.id != index:
        binding = environment.get(value.id)
        if isinstance(binding, _Binding) and binding.kind == 'int':
            return binding.slot
        if binding is None:
            from .native_constant_divisors import settled_module_constant
            known = settled_module_constant(g.source_unit, value)
            if known is not None:
                return g.literal(known)
    return None


def _matrix_scaled_add_prefix(g, stream, header, index, destination, source, operands, policy):
    """Borrow disjoint owned matrix rows once for a run of element updates."""
    from .native import _Binding, _MatrixInfo
    rows = []
    for access in (destination, source):
        row = access.value
        if not (isinstance(access.slice, ast.Name) and access.slice.id == index
                and isinstance(row, ast.Subscript) and isinstance(row.value, ast.Name)):
            return ""
        matrix = header.get(row.value.id)
        offset = _span_scalar(g, row.slice, index, header)
        if (not isinstance(matrix, _Binding) or matrix.kind != 'matrix_int'
                or not isinstance(matrix.info, _MatrixInfo) or offset is None):
            return ""
        rows.append((matrix.slot, offset))
    (left, i), (right, j) = rows
    if left == right:
        return ""
    coefficient, modulus = operands
    scale = _span_scalar(g, coefficient, index, header)
    divisor = None if modulus is None else _span_scalar(g, modulus, index, header)
    if isinstance(modulus, ast.Name) and divisor is not None:
        from .native_constant_divisors import module_constant
        constant = module_constant(g.source_unit, modulus)
        if constant is not None:
            divisor = g.literal(g.normalize(constant))
    if scale is None or (modulus is not None and divisor is None):
        return ""

    cursor = stream.iterator
    loop, start, last, dst, src, x, y, value, div = (g.temporary() for _ in range(9))
    guard = "" if divisor is None else f"let {div}={divisor};if {div}<=0{{return None;}}"
    reduction = ""
    if divisor is not None:
        reduction = f"let {value}={value}%{div};"
        if policy == ('true',):
            reduction += f"let {value}=if {value}<0{{{value}+{div}}}else{{{value}}};"
    return (
        f"let {cursor}={{let mut {loop}={cursor};"
        f"if let Some({last})=(||->Option<NativeInt>{{"
        f"let {start}=usize::try_from({loop}.start).ok()?;"
        f"let {last}=usize::try_from({loop}.end.checked_sub(1)?).ok()?;"
        f"if {start}>={last}{{return None;}}{guard}"
        f"let {dst}={left}.get_mut(usize::try_from({i}).ok()?)?.get_mut({start}..={last})?;"
        f"let {src}={right}.get(usize::try_from({j}).ok()?)?.get({start}..={last})?;"
        f"for ({x},&{y}) in {dst}[..{last}-{start}].iter_mut().zip({src}){{"
        f"let {value}={x}.wrapping_add(({scale}).wrapping_mul({y}));{reduction}*{x}={value};}}"
        f"Some({last} as NativeInt)}})(){{{loop}.start={last};}}{loop}}};"
    )


def multiply_add_prefix(g, node, stream, entry, header):
    """Run an eligible list update prefix over checked native spans."""
    from .native import _Binding
    from .native_bitwise_span_loops import update_spec
    from .native_types import ListType
    from .references import BuiltinIdentity, callable_reference

    if (g.bits not in {64, 128} or node.orelse or len(node.body) != 1
            or not isinstance(node.target, ast.Name) or stream.binding_checks
            or stream.range_capture is None or stream.iterator is None):
        return ""
    call = node.iter
    if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name)
            or not 1 <= len(call.args) <= 2 or call.keywords
            or any(isinstance(arg, ast.Starred) for arg in call.args)
            or callable_reference(g, call.func, entry) != BuiltinIdentity('range')):
        return ""
    spec = update_spec(node.body[0])
    if spec is None or spec[2] not in {'multiply_add', 'scaled_add', 'single_scaled_add', 'copy', 'reduce', 'add_scalar', 'conditional_add'}:
        return ""
    target, left, kind, operands, policy = spec
    index = node.target.id
    if kind == 'single_scaled_add' and isinstance(target.value, ast.Subscript):
        return _matrix_scaled_add_prefix(g, stream, header, index, target, left, operands, policy)
    if kind == 'copy':
        sources = (left,)
        coefficients, modulus = (), None
    elif kind == 'reduce':
        sources, coefficients = (), ()
        modulus, = operands
    elif kind in {'add_scalar', 'conditional_add'}:
        sources, coefficients, modulus = (), operands, None
    elif kind == 'single_scaled_add':
        coefficient, modulus = operands
        sources, coefficients = (left,), (coefficient,)
    else:
        right, *coefficients, modulus = operands
        sources = left, right
    if not isinstance(target.value, ast.Name) or target.value.id == index:
        return ""
    owner = target.value.id
    if any(not isinstance(src.value, ast.Name) or src.value.id != owner for src in sources):
        return ""
    storage = header.get(owner)
    if not isinstance(storage, _Binding) or storage.kind not in ('list_int', ListType('int')):
        return ""

    offsets = []
    for access in (target, *sources):
        term = access.slice
        if isinstance(term, ast.Name) and term.id == index:
            offsets.append('0')
            continue
        if not isinstance(term, ast.BinOp) or not isinstance(term.op, ast.Add):
            return ""
        delta = None
        for induction, offset in ((term.left, term.right), (term.right, term.left)):
            if isinstance(induction, ast.Name) and induction.id == index:
                delta = _span_scalar(g, offset, index, header)
                break
        if delta is None:
            return ""
        offsets.append(delta)
    divisor = '0' if modulus is None else _span_scalar(g, modulus, index, header)
    if divisor is None:
        return ""

    scales = [_span_scalar(g, coefficient, index, header) for coefficient in coefficients]
    if any(scale is None for scale in scales):
        return ""
    if kind == 'copy':
        g.has_copy_spans = True
        function = 'native_copy_span'
    elif kind == 'reduce':
        g.has_mod_reduce_spans = True
        function = 'native_mod_reduce_span'
    elif kind in {'add_scalar', 'conditional_add'}:
        g.has_add_scalar_spans = True
        function = 'native_conditional_add_span' if kind == 'conditional_add' else 'native_add_scalar_span'
    elif kind == 'scaled_add':
        g.has_scaled_add_spans = True
        function = 'native_scaled_add_span'
    elif kind == 'single_scaled_add':
        g.has_single_scaled_add_spans = True
        reduce = 'false' if modulus is None else 'true'
        function = f'native_single_scaled_add_span::<{reduce}>'
    else:
        g.has_multiply_add_spans = True
        reduce = 'false' if modulus is None else 'true'
        function = f'native_multiply_add_span::<{reduce}>'
    cursor = stream.iterator
    window, last = g.temporary(), g.temporary()
    args = (*offsets, *scales)
    if kind not in {'copy', 'add_scalar', 'conditional_add'}:
        args += (divisor, *policy)
    args = ','.join(args)
    return (
        f'let {cursor}={{let mut {window}={cursor};'
        f'if let Some({last})={window}.end.checked_sub(1){{'
        f'if {function}(&mut {storage.slot}[..],{window}.start,{last},{args})'
        f'{{{window}.start={last};}}}}{window}}};'
    )
