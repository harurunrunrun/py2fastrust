"""Exact integers for values that may exceed the native width (i64/i128).

A program enables wide integers only when it contains a constant integer that
does not fit the native width: a literal, or a constant expression such as
``(1 << N) - 1`` over module constants. Every other program keeps the
ordinary native integers unchanged. In an enabled program, ``a << b`` whose
operands are not constants that fold to a fitting value, and arithmetic or
bitwise operations with a wide operand, produce ``wide`` values. ``&``, ``|``
and ``^`` of two native integers always fit and stay native. ``bit_length``
and comparisons of wide values are native.

Wide values use the exact integer runtime with distinct names; values that
fit are stored inline without allocation.
"""
import ast
import re

WIDE = 'wide'
NARROW = frozenset({'int', 'bool', 'int_bool'})
INTEGRAL = NARROW | {WIDE}

_OPERATIONS = {ast.Add: 'add', ast.Sub: 'sub', ast.Mult: 'mul', ast.BitAnd: 'bitand',
               ast.BitOr: 'bitor', ast.BitXor: 'bitxor'}
_FALLIBLE = {ast.LShift: 'shl', ast.RShift: 'shr', ast.Mod: 'modulo'}


def _bits(integer):
    return {'i64': 64, 'i128': 128}.get(integer)


def _module_constants(tree):
    """Module names bound exactly once, to a constant integer expression."""
    stores = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            stores[node.id] = stores.get(node.id, 0) + 1
    constants = {}
    for statement in tree.body:
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name) and stores.get(statement.targets[0].id) == 1):
            value = fold(statement.value, constants)
            if value is not None:constants[statement.targets[0].id] = value
    return constants


def fold(node, constants):
    """The integer value of a closed constant expression, else None."""
    if isinstance(node, ast.Constant):
        return node.value if type(node.value) is int else None
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd, ast.Invert)):
        value = fold(node.operand, constants)
        if value is None:return None
        return -value if isinstance(node.op, ast.USub) else ~value if isinstance(node.op, ast.Invert) else value
    if isinstance(node, ast.BinOp):
        left, right = fold(node.left, constants), fold(node.right, constants)
        if left is None or right is None:return None
        operator = type(node.op)
        try:
            if operator is ast.Add:return left + right
            if operator is ast.Sub:return left - right
            if operator is ast.Mult and abs(left).bit_length() + abs(right).bit_length() <= 4096:return left * right
            if operator is ast.LShift and 0 <= right <= 4096:return left << right
            if operator is ast.RShift and right >= 0:return left >> right
            if operator is ast.BitAnd:return left & right
            if operator is ast.BitOr:return left | right
            if operator is ast.BitXor:return left ^ right
            if operator is ast.FloorDiv and right:return left // right
            if operator is ast.Mod and right:return left % right
            if operator is ast.Pow and 0 <= right and abs(left).bit_length() * right <= 4096:return left ** right
        except (OverflowError, ValueError, ZeroDivisionError):
            return None
    return None


def _fits(value, bits):
    return -(1 << (bits - 1)) <= value < (1 << (bits - 1))


# Builtins whose integer arguments are rendered or compared exactly.
_EXACT_CALLS = {'print', 'str', 'repr', 'hex', 'bin', 'oct', 'format', 'abs', 'int', 'min', 'max'}


def _parents(tree):
    parents = {}
    loads = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):parents[child] = parent
        if isinstance(parent, ast.Name) and isinstance(parent.ctx, ast.Load):
            loads.setdefault(parent.id, []).append(parent)
    parents[None] = loads
    # Functions and classes the source defines take any Python argument.
    parents[False] = {node.name for node in ast.walk(tree)
                      if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    return parents


def _carried(parents, node, seen=None):
    """Whether this value reaches only places that keep an exact wide value.

    Builtin arguments, subscripts and slice bounds keep the integer mode's
    fixed-width normalization, which their lowerings implement. A name keeps
    a wide value only if every read of that name does.
    """
    import builtins
    while True:
        parent = parents.get(node)
        if isinstance(parent, (ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.IfExp)):
            # The truth of a wide value is exact.
            if isinstance(parent, ast.IfExp) and node is parent.test:return True
            # A %-format operand is converted by the formatting directive.
            if (isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Mod) and node is not parent.left
                    and isinstance(parent.left, (ast.Constant, ast.JoinedStr)) and not isinstance(getattr(parent.left, 'value', ''), int)):
                return False
            node = parent
            continue
        if isinstance(parent, ast.keyword):
            node, parent = parent, parents.get(parent)
        if isinstance(parent, ast.Call):
            if node is parent.func:return False
            function = parent.func
            if isinstance(function, ast.Name):
                return function.id in _EXACT_CALLS or function.id in parents[False]
            return False
        if isinstance(parent, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
            if not all(isinstance(target, ast.Name) for target in targets):return True
            seen = set() if seen is None else seen
            for target in targets:
                if target.id in seen:continue
                seen.add(target.id)
                if not all(_carried(parents, load, seen) for load in parents[None].get(target.id, ())):return False
            return True
        if isinstance(parent, (ast.If, ast.While, ast.Assert)) and node is parent.test:return True
        # The exact integer methods of a wide value.
        if (isinstance(parent, ast.Attribute) and parent.attr in ('bit_length', 'bit_count')
                and isinstance(parents.get(parent), ast.Call) and parents[parent].func is parent
                and not parents[parent].args and not parents[parent].keywords):return True
        return isinstance(parent, (ast.Compare, ast.Return, ast.List, ast.Tuple, ast.Set, ast.Dict,
                                   ast.Expr, ast.FormattedValue))


def _top(model, node, constants):
    unit = model.unit
    source = unit.original_unit(node) if hasattr(unit, 'original_unit') else unit
    parents = model._native_wide_parents.get(id(source)) or _parents(source.tree)
    while isinstance(parents.get(node), (ast.BinOp, ast.UnaryOp)) and fold(parents[node], constants) is not None:
        node = parents[node]
    return node


def _context(model, node):
    unit = model.unit
    source = unit.original_unit(node) if hasattr(unit, 'original_unit') else unit
    cache = model.__dict__.setdefault('_native_wide_parents', {})
    parents = cache.get(id(source))
    if parents is None:parents = cache[id(source)] = _parents(source.tree)
    return _carried(parents, node)


import contextlib
import contextvars

_DISABLED = contextvars.ContextVar('native_wide_disabled', default=False)


@contextlib.contextmanager
def disabled():
    """Generate with the integer mode's fixed-width wrapping for every value."""
    token = _DISABLED.set(True)
    try:yield
    finally:_DISABLED.reset(token)


def program_enabled(program, integer):
    from types import SimpleNamespace
    return any(enabled(SimpleNamespace(integer=integer, unit=unit)) for unit in program.units)


def requires_frames(unit, integer):
    """Exact wide integers are lowered on the frame path only."""
    from types import SimpleNamespace
    return enabled(SimpleNamespace(integer=integer, unit=unit))


def enabled(model):
    """Whether this program contains a constant integer beyond the native width."""
    if _DISABLED.get():return False
    cached = getattr(model, '_native_wide_enabled', None)
    if cached is not None:return cached
    bits = _bits(model.integer)
    result = False
    unit = getattr(model, 'unit', None)
    if bits is not None and unit is not None:
        units = getattr(unit, 'source_units', None) or (unit,)
        for source in units:
            constants = _module_constants(source.tree)
            parents = None
            for node in ast.walk(source.tree):
                if isinstance(node, (ast.Constant, ast.BinOp, ast.UnaryOp)):
                    value = fold(node, constants)
                    if value is not None and not _fits(value, bits):
                        parents = parents or _parents(source.tree)
                        if not _carried(parents, node):continue
                        top = node
                        while isinstance(parents.get(top), (ast.BinOp, ast.UnaryOp)) and fold(parents[top], constants) is not None:
                            top = parents[top]
                        if _fits(fold(top, constants), bits):continue
                        result = True
                        break
            if result:break
    model._native_wide_enabled = result
    return result


def _constant_fits(model, node):
    unit = model.unit
    source = unit.original_unit(node) if hasattr(unit, 'original_unit') else unit
    cache = model.__dict__.setdefault('_native_wide_constants', {})
    constants = cache.get(id(source))
    if constants is None:constants = cache[id(source)] = _module_constants(source.tree)
    value = fold(node, constants)
    return value is not None and _fits(value, _bits(model.integer))


def _foldable(model, node):
    unit = model.unit
    source = unit.original_unit(node) if hasattr(unit, 'original_unit') else unit
    cache = model.__dict__.setdefault('_native_wide_constants', {})
    constants = cache.get(id(source))
    if constants is None:constants = cache[id(source)] = _module_constants(source.tree)
    return fold(node, constants) is not None


def constant(model, node):
    """The exact value of a constant expression beyond the native width."""
    if not enabled(model) or not isinstance(node, (ast.Constant, ast.BinOp, ast.UnaryOp)):return None
    unit = model.unit
    source = unit.original_unit(node) if hasattr(unit, 'original_unit') else unit
    cache = model.__dict__.setdefault('_native_wide_constants', {})
    constants = cache.get(id(source))
    if constants is None:constants = cache[id(source)] = _module_constants(source.tree)
    value = fold(node, constants)
    if value is None or _fits(value, _bits(model.integer)) or not _context(model, node):return None
    # A part of a constant expression whose whole value fits is folded with it.
    top = _top(model, node, constants)
    if top is not node and _fits(fold(top, constants), _bits(model.integer)):return None
    return value


def literal(value):
    """Rust code of an exact WideInt constant."""
    digits = []
    magnitude = abs(value)
    while magnitude:
        digits.append(magnitude & 0xffffffff)
        magnitude >>= 32
    return f'WideInt::exact_parts({str(value < 0).lower()},vec![{",".join(str(digit) + "_u32" for digit in digits)}])'


def analyze_binary(model, plan, node, operator, left, right, identity=None):
    """The wide result cell of this integer operation, if it is wide."""
    if not enabled(model):return None
    if constant(model, node) is not None:
        model.native_wide_used = True
        return model.cell(plan, node, WIDE, identity=identity)
    a, b = left.root().tag, right.root().tag
    if a not in INTEGRAL or b not in INTEGRAL:return None
    kind = type(operator)
    if WIDE in (a, b):
        if kind in _OPERATIONS or kind in _FALLIBLE or kind is ast.FloorDiv:
            model.native_wide_used = True
            return model.cell(plan, node, WIDE, identity=identity)
        from .native_classes import ClassUnsupported
        raise ClassUnsupported(node, 'this operator on an exact wide integer is not implemented', proof='wide integer operator')
    if kind is ast.LShift and not (isinstance(node, ast.BinOp) and _foldable(model, node)):
        model.native_wide_used = True
        return model.cell(plan, node, WIDE, identity=identity)
    return None


def contains(kind):
    """Whether a solved kind can hold a wide integer."""
    from .native_types import ListType, TupleType, TupleSequenceType, UnionType, NullableType
    if kind == WIDE:return True
    if isinstance(kind, (ListType, TupleSequenceType)):return contains(kind.element)
    if isinstance(kind, TupleType):return any(contains(field) for field in kind.fields)
    if isinstance(kind, UnionType):return any(contains(part) for part in kind.alternatives)
    if isinstance(kind, NullableType):return contains(kind.value)
    return False


def promote(emitter, value):
    """Rust code of a WideInt holding this integral value."""
    if value.kind == WIDE:return f'({value.code}).clone()'
    if value.kind == 'bool':return f'WideInt::exact_small(({value.code}) as i128)'
    return f'WideInt::exact_small(({emitter.number(value)}) as i128)'


def emit_binary(emitter, operator, left, right, node, wanted):
    from .native_classes import Expression
    value = constant(emitter.model, node)
    if value is not None:
        emitter.model.native_wide_used = True
        exact = Expression(literal(value), WIDE)
        return Expression(emitter.coerce(exact, wanted, node), wanted) if wanted not in (None, WIDE) else exact
    if left.kind not in INTEGRAL or right.kind not in INTEGRAL:return None
    if WIDE not in (left.kind, right.kind) and wanted != WIDE:
        record = emitter.model.records.get((emitter.plan.index, id(node)))
        if record is None or record.root().tag != WIDE:return None
    first, second = emitter.fresh(), emitter.fresh()
    setup = f'let {first}={promote(emitter, left)};let {second}={promote(emitter, right)};'
    kind = type(operator)
    if kind in _OPERATIONS:code = f'{first}.{_OPERATIONS[kind]}(&{second})'
    elif kind in _FALLIBLE:code = emitter.at(f'{first}.{_FALLIBLE[kind]}(&{second})', node)
    elif kind is ast.FloorDiv:code = '(' + emitter.at(f'{first}.divmod(&{second})', node) + ').0'
    else:return None
    emitter.model.native_wide_used = True
    value = Expression('{' + setup + code + '}', WIDE)
    return Expression(emitter.coerce(value, wanted, node), wanted) if wanted not in (None, WIDE) else value


def narrow(emitter, value, node):
    """A native integer from a wide value, wrapping as the fixed-width mode does."""
    return f'(({value.code}).wrapping_i128() as NativeInt)'


def runtime(model):
    if not getattr(model, 'native_wide_used', False):return ''
    from importlib import resources
    source = resources.files('py2fastrust').joinpath('runtime', 'integer.rs').read_text(encoding='utf-8')
    source = re.sub(r'\bInt(Repr|Magnitude|DivisionCache)?\b', lambda match: 'Wide' + match.group(0), source)
    # Runtime hooks edit the native integer's own functions; the wide copy keeps
    # distinct method names so each hook still matches exactly one definition.
    source = re.sub(r'\bparse_digits\b', 'wide_parse_digits', source)
    source = source.replace('INT_BITS', 'WIDE_INT_BITS').replace('WIDE_WIDE_INT_BITS', 'WIDE_INT_BITS')
    from .native_integer_digit_limits import active as digit_limits_active
    # str() follows the current sys.set_int_max_str_digits() limit when the
    # program changes it, else CPython's default limit.
    limit = ('fn wide_digit_limit()->usize{native_int_digit_limit()}' if digit_limits_active(model)
             else 'fn wide_digit_limit()->usize{4300}')
    return 'const WIDE_INT_BITS:u32=0;\n' + source + WIDE_TEXT + limit + '\n'


# str() of a wide value obeys CPython's default 4300-digit conversion limit.
WIDE_TEXT = r'''
impl WideInt {
    // The low 128 bits in two's complement, the fixed-width wrapping result.
    fn wrapping_i128(&self)->i128{
        if let Some(value)=self.to_i128(){return value;}
        let mut low=0u128;
        for (index,word) in self.magnitude().iter().take(4).enumerate(){low|=(*word as u128)<<(32*index);}
        let low=low as i128;
        if self.is_negative(){low.wrapping_neg()}else{low}
    }
}
fn wide_decimal_text(value:&WideInt)->Result<String,String> {
    if value.bit_length()<=2126{return Ok(value.to_string());}
    let limit=wide_digit_limit();
    if limit==0{return Ok(value.to_string());}
    let error=||format!("ValueError: Exceeds the limit ({limit} digits) for integer string conversion; use sys.set_int_max_str_digits() to increase the limit");
    if value.bit_length()>limit.saturating_mul(4){return Err(error());}
    let text=value.to_string();
    if text.len()-usize::from(value.is_negative())>limit{return Err(error());}
    Ok(text)
}
'''


def sentinel_width(program, integer):
    """'i128' when an i64 program's wide constants are only sentinels.

    A constant beyond 64 bits that fits 128 bits stays exact on 128-bit native
    integers when the value is only compared, passed to min/max, stored,
    repeated in a list, or printed, never used in arithmetic. Variable left
    shifts would otherwise be exact wide values, so they keep the wide path.
    """
    if integer != 'i64' or _DISABLED.get():return None
    found = False
    for unit in program.units:
        tree = unit.tree
        constants = _module_constants(tree)
        parents = None
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.LShift) and fold(node, constants) is None:
                return None
            if not isinstance(node, (ast.Constant, ast.BinOp, ast.UnaryOp)):continue
            value = fold(node, constants)
            if value is None or _fits(value, 64):continue
            parents = parents or _parents(tree)
            if not _carried(parents, node):continue
            top = node
            while isinstance(parents.get(top), (ast.BinOp, ast.UnaryOp)) and fold(parents[top], constants) is not None:
                top = parents[top]
            value = fold(top, constants)
            if _fits(value, 64):continue
            if not _fits(value, 128) or not _sentinel(parents, top, set()):return None
            found = True
    return 'i128' if found else None


def _sentinel(parents, node, seen):
    """Whether a value reaches only comparisons, min/max, storage and output."""
    while True:
        parent = parents.get(node)
        if isinstance(parent, ast.Compare):return True
        if isinstance(parent, ast.Expr):return True
        if isinstance(parent, ast.Call):
            if node is parent.func or not isinstance(parent.func, ast.Name):return False
            if parent.func.id in ('print', 'str', 'repr', 'len'):return True
            if parent.func.id in ('min', 'max'):
                node = parent
                continue
            return False
        if isinstance(parent, (ast.Starred, ast.List, ast.Tuple, ast.Set)):
            node = parent
            continue
        if isinstance(parent, ast.IfExp) and node is not parent.test:
            node = parent
            continue
        if isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Mult) and isinstance(node, (ast.List, ast.Tuple)):
            node = parent
            continue
        if isinstance(parent, ast.Subscript) and node is parent.value and isinstance(parent.ctx, ast.Load):
            node = parent
            continue
        if isinstance(parent, ast.Subscript) and node is parent.value:return True
        if isinstance(parent, ast.Assign) and node is parent.value:
            for target in parent.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):target = target.value
                if not isinstance(target, ast.Name):return False
                if target.id in seen:continue
                seen.add(target.id)
                if not all(_sentinel(parents, load, seen) for load in parents[None].get(target.id, ())):return False
            return True
        return False
