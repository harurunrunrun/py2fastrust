"""Lower guarded parallel spans to a single typed slice update."""
import ast


ZERO_OFFSET = object()


def offset(emitter, index, target):
    if (isinstance(index, ast.Name) and emitter.model.resolved_name(emitter.plan, index) == target
            and emitter.kind(index) == 'int'):
        return ZERO_OFFSET
    if not isinstance(index, ast.BinOp) or not isinstance(index.op, ast.Add):
        return None
    model = emitter.model
    for induction, base in ((index.left, index.right), (index.right, index.left)):
        if (isinstance(induction, ast.Name) and model.resolved_name(emitter.plan, induction) == target
                and isinstance(base, (ast.Name, ast.Constant)) and emitter.kind(base) == 'int'):
            if not isinstance(base, ast.Name) or model.resolved_name(emitter.plan, base) != target:
                return base
    return None


def same_element(left, right):
    return (isinstance(left, ast.Subscript) and isinstance(right, ast.Subscript)
            and ast.compare(left.value, right.value) and ast.compare(left.slice, right.slice))


def scaled_source(product):
    if not isinstance(product, ast.BinOp) or not isinstance(product.op, ast.Mult):
        return None
    for access, scale in ((product.left, product.right), (product.right, product.left)):
        if isinstance(access, ast.Subscript) and isinstance(scale, (ast.Name, ast.Constant)):
            return access, scale
    return None


def conditional_increment(target, value):
    if not isinstance(value, ast.IfExp) or not isinstance(value.test, ast.Compare):
        return None
    test = value.test
    if len(test.ops) != 1 or not isinstance(test.ops[0], ast.GtE):
        return None
    total, body = value.orelse, value.body
    modulus = test.comparators[0]
    if (not isinstance(total, ast.BinOp) or not isinstance(total.op, ast.Add)
            or not isinstance(body, ast.BinOp) or not isinstance(body.op, ast.Sub)
            or not ast.compare(test.left, total) or not ast.compare(body.left, total)
            or not ast.compare(body.right, modulus)):
        return None
    if same_element(target, total.left) and isinstance(total.right, (ast.Name, ast.Constant)):
        return total.right, modulus
    return None


def update_spec(statement):
    if isinstance(statement, ast.AugAssign):
        if isinstance(statement.op, ast.Mod) and isinstance(statement.target, ast.Subscript):
            from .native_arithmetic import rust
            return statement.target, statement.target, 'reduce', (statement.value,), ('false' if rust() else 'true',)
        opcode = {ast.BitXor: 0, ast.BitAnd: 1, ast.BitOr: 2}.get(type(statement.op))
        if opcode is not None:
            return statement.target, statement.value, 'bitwise', (), (str(opcode),)
        product = statement.value
        if (isinstance(statement.op, ast.Add) and isinstance(statement.target, ast.Subscript)
                and isinstance(product, (ast.Name, ast.Constant))):
            return statement.target, statement.target, 'add_scalar', (product,), ()
        if (isinstance(statement.op, ast.Add) and isinstance(statement.target, ast.Subscript)
                and isinstance(product, ast.BinOp) and isinstance(product.op, ast.Mult)
                and isinstance(product.left, ast.Subscript) and isinstance(product.right, ast.Subscript)):
            return statement.target, product.left, 'multiply_add', (product.right, None), ('false',)
        if isinstance(statement.op, ast.Add) and isinstance(statement.target, ast.Subscript):
            scaled = scaled_source(product)
            if scaled is not None:
                source, coefficient = scaled
                return statement.target, source, 'single_scaled_add', (coefficient, None), ('false',)
    if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
        return None
    target, = statement.targets
    value = statement.value
    if isinstance(target, ast.Subscript) and isinstance(value, ast.Subscript):
        return target, value, 'copy', (), ()
    increment = conditional_increment(target, value)
    if increment is not None:
        return target, target, 'conditional_add', increment, ()
    if not isinstance(value, ast.BinOp) or not isinstance(value.op, ast.Mod):
        return None
    numerator = value.left
    if isinstance(numerator, ast.BinOp) and isinstance(numerator.op, ast.Add):
        old, product = numerator.left, numerator.right
        if same_element(target, product):
            old, product = product, old
        if (same_element(target, old) and isinstance(product, ast.BinOp) and isinstance(product.op, ast.Mult)
                and isinstance(product.left, ast.Subscript) and isinstance(product.right, ast.Subscript)):
            from .native_arithmetic import rust
            return target, product.left, 'multiply_add', (product.right, value.right), ('false' if rust() else 'true',)
        if same_element(target, old):
            scaled = scaled_source(product)
            if scaled is not None:
                from .native_arithmetic import rust
                source, coefficient = scaled
                return target, source, 'single_scaled_add', (coefficient, value.right), ('false' if rust() else 'true',)
        if isinstance(old, ast.BinOp) and isinstance(old.op, ast.Add) and same_element(target, old.left):
            first, second = scaled_source(old.right), scaled_source(product)
            if first is not None and second is not None:
                source, scale = first
                second_source, second_scale = second
                from .native_arithmetic import rust
                return (target, source, 'scaled_add', (second_source, scale, second_scale, value.right),
                        ('false' if rust() else 'true',))
    if not isinstance(numerator, ast.BinOp) or not isinstance(numerator.op, ast.Sub):
        return None
    old, product = numerator.left, numerator.right
    if not isinstance(product, ast.BinOp) or not isinstance(product.op, ast.Mult):
        return None
    bias = None
    if isinstance(old, ast.BinOp) and isinstance(old.op, ast.Add):
        if same_element(target, old.right):
            bias, old = old.left, old.right
        elif same_element(target, old.left):
            bias, old = old.right, old.left
    if not same_element(target, old):
        return None
    if isinstance(product.right, ast.Subscript):
        scale, source = product.left, product.right
    else:
        scale, source = product.right, product.left
    from .native_arithmetic import rust
    return target, source, 'modular', (bias, scale, value.right), ('false' if rust() else 'true',)


def emit(emitter, node, source):
    if emitter.model.integer == 'bigint':
        return emit_masked_xor(emitter, node, source)
    from .native_additive_spans import emit as additive
    summed=additive(emitter,node,source)
    if summed is not None:return summed
    if (emitter.model.integer not in {'i64', 'i128'} or source.kind != 'range'
            or not isinstance(node.target, ast.Name) or node.orelse or len(node.body) != 1):
        return None
    operation = update_spec(node.body[0])
    if operation is None:
        return None
    destination, operand, kind, parameters, arguments = operation
    if not all(isinstance(x, ast.Subscript) for x in (destination, operand)):
        return None
    from .native_classes import Expression
    from .native_list_access_regions import selected
    region = selected(emitter, destination.value)
    other = selected(emitter, operand.value)
    target = emitter.model.resolved_name(emitter.plan, node.target)
    if emitter.kind(node.target) != 'int':
        return None
    if (target not in emitter.plan.locals or emitter.model.lexical.field_for(node.target) is not None
            or emitter.model.namespace.owns(emitter.plan, node.target)):
        return None
    if region is None or other is None or region.guard != other.guard or not region.mutable:
        if kind=='multiply_add':
            return independent_product(emitter,node,source,target,destination,operand,*parameters,*arguments)
        return None
    if region.kind.element != 'int':
        return None
    left = offset(emitter, destination.slice, target)
    right = offset(emitter, operand.slice, target)
    if left is None or right is None:
        return None
    if kind in {'multiply_add', 'scaled_add'}:
        second, *scalars = parameters
        second_region = selected(emitter, second.value)
        if second_region is None or second_region.guard != region.guard:
            return None
        second_offset = offset(emitter, second.slice, target)
        if second_offset is None:
            return None
        parameters = (second_offset, *scalars)
    for parameter in parameters:
        if parameter is None:
            continue
        if not isinstance(parameter, (ast.Name, ast.Constant)) or emitter.kind(parameter) != 'int':
            return None
        if isinstance(parameter, ast.Name) and emitter.model.resolved_name(emitter.plan, parameter) == target:
            return None

    # Guard failures abandon the speculative reads and let the ordinary loop
    # preserve both the partial writes and the original exception site.
    access = region.checked(emitter, destination.value)
    setup = []
    numbers = []
    registry = getattr(emitter.model, 'scalar_heap_constants', None)
    for item in ((left, *parameters) if kind in {'reduce', 'add_scalar', 'conditional_add'} else (left, right, *parameters)):
        if item is None or item is ZERO_OFFSET:
            numbers.append(emitter.literal(0))
            continue
        prelude, value = emitter.capture(emitter.expression(item))
        setup.append(prelude)
        fact = None
        if registry is not None and registry.reason is None:
            fact = registry.graph.constant(registry.expr(emitter.plan, item))
        if fact is not None and fact.kind == 'int':
            setup.append(f'let _={emitter.number(value)};')
            numbers.append(emitter.literal(fact.low))
        else:
            numbers.append(emitter.number(value))
    args = ','.join((*numbers, *arguments))
    values = region.storage(True)
    loop = source.code
    arguments_code = f'&{loop}'
    if kind == 'copy':
        function = 'native_copy_span'
        arguments_code = f'{loop}.start,{loop}.stop'
    elif kind in {'add_scalar', 'conditional_add'}:
        function = 'native_conditional_add_span' if kind == 'conditional_add' else 'native_add_scalar_span'
        arguments_code = f'{loop}.start,{loop}.stop'
    elif kind == 'reduce':
        function = 'native_mod_reduce_span'
        arguments_code = f'{loop}.start,{loop}.stop'
    elif kind in {'multiply_add', 'scaled_add', 'single_scaled_add'}:
        arguments_code = f'{loop}.start,{loop}.stop'
        reduce = 'true' if parameters[-1] is not None else 'false'
        if kind == 'scaled_add':
            function = 'native_scaled_add_span'
        elif kind == 'single_scaled_add':
            function = f'native_single_scaled_add_span::<{reduce}>'
        else:
            function = f'native_multiply_add_span::<{reduce}>'
    else:
        function = f'class_{kind}_span'
    try_guard = (
        f'({loop}.step==1&&{loop}.start<{loop}.stop&&'
        '(||->ClassResult<bool>{'
        f'let _={access};{"".join(setup)}'
        f'Ok({function}(&mut {values}[..],{arguments_code},{args}))'
        '})().unwrap_or(false))'
    )
    if kind == 'bitwise':
        emitter.model.bitwise_span_loops = True
    elif kind == 'copy':
        emitter.model.copy_span_loops = True
    elif kind == 'reduce':
        emitter.model.mod_reduce_span_loops = True
    elif kind in {'add_scalar', 'conditional_add'}:
        emitter.model.add_scalar_span_loops = True
    elif kind == 'multiply_add':
        emitter.model.multiply_add_span_loops = True
    elif kind == 'scaled_add':
        emitter.model.scaled_add_span_loops = True
    elif kind == 'single_scaled_add':
        emitter.model.single_scaled_add_span_loops = True
    else:
        emitter.model.modular_span_loops = True
    return try_guard, emitter.assign(node.target, Expression(f'({loop}.stop-1)', 'int'))


def independent_product(emitter,node,source,target,dest,left,right,modulus,python):
    from .native_classes import Expression
    from .native_module_data import selected as direct_global
    from .native_types import ListType

    if any(emitter.list_access_regions):
        return None
    parts=(dest,left,right)
    if not all(isinstance(item,ast.Subscript) and isinstance(item.value,ast.Name)
               and offset(emitter,item.slice,target) is ZERO_OFFSET
               and emitter.kind(item.value)==ListType('int')
               and direct_global(emitter,item.value) is None for item in parts):
        return None
    model=emitter.model
    names={model.resolved_name(emitter.plan,item.value) for item in parts}
    if len(names)<2 or any(names.intersection(getattr(emitter,attribute,{}))
                           for attribute in ('owned_local_lists','owned_matrices','record_places')):
        return None
    setup=[]
    handles=[]
    for item in parts:
        before,value=emitter.capture(emitter.expression(item.value))
        setup.append(before)
        handles.append(value.code)
    if modulus is not None:
        if (not isinstance(modulus,(ast.Name,ast.Constant)) or emitter.kind(modulus)!='int'
                or isinstance(modulus,ast.Name) and model.resolved_name(emitter.plan,modulus)==target):
            return None
        before,value=emitter.capture(emitter.expression(modulus))
        setup.append(before)
        divisor=emitter.number(value)
        registry=getattr(model,'scalar_heap_constants',None)
        fact=None if registry is None or registry.reason is not None else registry.graph.constant(registry.expr(emitter.plan,modulus))
        if fact is not None and fact.kind=='int':
            setup.append(f'let _={divisor};')
            divisor=emitter.literal(fact.low)
    else:
        divisor=emitter.literal(0)
    destination,a,b=handles
    loop=source.code
    reduce=str(modulus is not None).lower()
    guard=(
        f'({loop}.step==1&&{loop}.start<{loop}.stop&&(||->ClassResult<bool>{{'
        +''.join(setup)+
        f'if Rc::ptr_eq(&{destination},&{a})||Rc::ptr_eq(&{destination},&{b}){{return Ok(false);}}'
        f'let result=native_independent_product::<{reduce}>(&mut {destination}.borrow_mut(),&{a}.borrow(),&{b}.borrow(),'
        f'{loop}.start,{loop}.stop,{divisor},{python});Ok(result)'
        '})().unwrap_or(false))'
    )
    model.independent_product_spans=True
    return guard,emitter.assign(node.target,Expression(f'({loop}.stop-1)','int'))


def emit_masked_xor(emitter, node, source):
    """Apply an invariant row to bit-selected rows of an already leased list."""
    if (source.kind != 'range' or not isinstance(node.target, ast.Name)
            or node.orelse or len(node.body) != 1):
        return None
    statement = node.body[0]
    if (not isinstance(statement, ast.If) or statement.orelse or len(statement.body) != 1
            or not isinstance(statement.test, ast.BoolOp) or not isinstance(statement.test.op, ast.And)
            or len(statement.test.values) != 2):
        return None
    update = statement.body[0]
    if (not isinstance(update, ast.AugAssign) or not isinstance(update.op, ast.BitXor)
            or not isinstance(update.target, ast.Subscript) or not isinstance(update.value, ast.Subscript)):
        return None
    item, pivot = update.target.slice, update.value.slice
    if not all(isinstance(part, ast.Name) for part in (update.target.value, update.value.value, item, pivot)):
        return None
    if not ast.compare(update.target.value, update.value.value):
        return None
    target = emitter.model.resolved_name(emitter.plan, node.target)
    if (emitter.model.resolved_name(emitter.plan, item) != target
            or emitter.model.resolved_name(emitter.plan, pivot) == target
            or target not in emitter.plan.locals
            or emitter.model.lexical.field_for(node.target) is not None
            or emitter.model.namespace.owns(emitter.plan, node.target)):
        return None
    comparison, mask = statement.test.values
    if not (isinstance(comparison, ast.Compare) and len(comparison.ops) == 1
            and isinstance(comparison.ops[0], ast.NotEq)
            and ((ast.compare(comparison.left, item) and ast.compare(comparison.comparators[0], pivot))
                 or (ast.compare(comparison.left, pivot) and ast.compare(comparison.comparators[0], item)))):
        return None
    from .native_integer_windows import split
    selected_window = split(mask)
    if selected_window is None:
        return None
    shifted, bitmask = selected_window
    shift = shifted.right
    if (bitmask != 1 or not same_element(shifted.left, update.target)
            or not isinstance(shift, (ast.Name, ast.Constant))
            or emitter.kind(shift) != 'int' or emitter.kind(pivot) != 'int'
            or isinstance(shift, ast.Name) and emitter.model.resolved_name(emitter.plan, shift) == target):
        return None
    from .native_list_access_regions import selected
    region = selected(emitter, update.target.value)
    if region is None or not region.mutable or region.kind.element != 'int':
        return None
    index_setup, index_value = emitter.capture(emitter.expression(pivot))
    shift_setup, shift_value = emitter.capture(emitter.expression(shift))
    access = region.checked(emitter, update.target.value)
    loop = source.code
    guard = (
        '(||->ClassResult<bool>{'
        f'let _={access};{index_setup}{shift_setup}'
        f'Ok(class_masked_xor_span(&mut {region.storage(True)}[..],&{loop},'
        f'&({emitter.number(index_value)}),&({emitter.number(shift_value)})))'
        '})().unwrap_or(false)'
    )
    from .native_classes import Expression
    emitter.model.masked_xor_span_loops = True
    last = Expression(f'{loop}.stop.sub(&class_from_usize(1))', 'int')
    return guard, emitter.assign(node.target, last)


def runtime(model):
    bitwise = getattr(model, 'bitwise_span_loops', False)
    copy = getattr(model, 'copy_span_loops', False)
    reduce = getattr(model, 'mod_reduce_span_loops', False)
    add_scalar = getattr(model, 'add_scalar_span_loops', False)
    modular = getattr(model, 'modular_span_loops', False)
    multiply_add = getattr(model, 'multiply_add_span_loops', False)
    scaled_add = getattr(model, 'scaled_add_span_loops', False)
    single_scaled_add = getattr(model, 'single_scaled_add_span_loops', False)
    masked_xor = getattr(model, 'masked_xor_span_loops', False)
    independent = getattr(model, 'independent_product_spans', False)
    additive = getattr(model, 'additive_spans', False)
    if not (bitwise or modular or multiply_add or scaled_add or single_scaled_add or copy or reduce or add_scalar or masked_xor or independent or additive):
        return ''
    pieces = []
    if bitwise or modular:
        pieces.append("""
#[inline]
fn class_disjoint_span<'a>(values:&'a mut [NativeInt], range:&ClassRange, left:NativeInt, right:NativeInt)
        ->Option<(&'a mut [NativeInt], &'a [NativeInt])> {
    let (Ok(start),Ok(stop),Ok(left),Ok(right))=(
        usize::try_from(range.start),usize::try_from(range.stop),
        usize::try_from(left),usize::try_from(right),
    ) else {return None;};
    let (le,re)=(left.checked_add(stop)?,right.checked_add(stop)?);
    if le>values.len() || re>values.len() {return None;}
    let (lb,rb)=(left+start,right+start);
    if le<=rb {
        let (lo,hi)=values.split_at_mut(rb);
        Some((&mut lo[lb..le],&hi[..re-rb]))
    } else if re<=lb {
        let (lo,hi)=values.split_at_mut(lb);
        Some((&mut hi[..le-lb],&lo[rb..re]))
    } else {None}
}
""")
    if bitwise:
        pieces.append("""
#[inline]
fn class_bitwise_span(values:&mut [NativeInt], range:&ClassRange, left:NativeInt, right:NativeInt, op:u8)->bool {
    let Some((dst,src))=class_disjoint_span(values,range,left,right) else {return false;};
    match op {
        0=>dst.iter_mut().zip(src).for_each(|(x,&y)|*x^=y),
        1=>dst.iter_mut().zip(src).for_each(|(x,&y)|*x&=y),
        _=>dst.iter_mut().zip(src).for_each(|(x,&y)|*x|=y),
    }
    true
}
""")
    if copy:
        pieces.append(COPY_KERNEL)
    if reduce:
        pieces.append(MOD_REDUCE_KERNEL)
    if add_scalar:
        pieces.append(ADD_SCALAR_KERNEL)
    if modular:
        pieces.append("""
#[inline(always)]
fn class_modular_span(values:&mut [NativeInt], range:&ClassRange, left:NativeInt, right:NativeInt,
                      bias:NativeInt, scale:NativeInt, modulus:NativeInt, python:bool)->bool {
    if modulus<=0 {return false;}
    let Some((dst,src))=class_disjoint_span(values,range,left,right) else {return false;};
    for (x,&y) in dst.iter_mut().zip(src) {
        let r=x.wrapping_add(bias).wrapping_sub(scale.wrapping_mul(y)) % modulus;
        *x=if python && r<0 {r+modulus} else {r};
    }
    true
}
""")
    if multiply_add or scaled_add or single_scaled_add:
        pieces.append(THREE_SPAN_RUNTIME)
    if multiply_add:
        pieces.append(MULTIPLY_ADD_KERNEL)
    if scaled_add:
        pieces.append(SCALED_ADD_KERNEL)
    if single_scaled_add:
        pieces.append(SINGLE_SCALED_ADD_KERNEL)
    if masked_xor:
        pieces.append(MASKED_XOR_KERNEL)
    if independent:
        pieces.append(INDEPENDENT_PRODUCT_KERNEL)
    if additive:
        from .native_additive_spans import RUNTIME
        pieces.append(RUNTIME)
    return ''.join(pieces)


INDEPENDENT_PRODUCT_KERNEL = """
#[inline(always)]
fn native_independent_product<const REDUCE:bool>(out:&mut [NativeInt],a:&[NativeInt],b:&[NativeInt],
        start:NativeInt,stop:NativeInt,modulus:NativeInt,python:bool)->bool {
    if REDUCE && modulus<=0 {return false;}
    let (Ok(start),Ok(stop))=(usize::try_from(start),usize::try_from(stop)) else {return false;};
    let (Some(out),Some(a),Some(b))=(out.get_mut(start..stop),a.get(start..stop),b.get(start..stop))
        else {return false;};
    for ((value,&a),&b) in out.iter_mut().zip(a).zip(b) {
        let sum=value.wrapping_add(a.wrapping_mul(b));
        *value=if REDUCE {
            let remainder=sum % modulus;
            if python && remainder<0 {remainder+modulus} else {remainder}
        } else {sum};
    }
    true
}
"""


MASKED_XOR_KERNEL = """
fn class_masked_xor_span(values:&mut [NativeInt], range:&ClassRange,
                         pivot:&NativeInt, shift:&NativeInt)->bool {
    if range.step.to_usize()!=Some(1) {return false;}
    let (Some(start),Some(stop),Some(pivot),Some(bit))=(
        range.start.to_usize(),range.stop.to_usize(),pivot.to_usize(),shift.to_usize()
    ) else {return false;};
    if start>=stop || stop>values.len() || pivot>=values.len() {return false;}
    let other=values[pivot].clone();
    let limb=bit/32;
    let mask=1_u32<<(bit%32);
    for (position,value) in values[start..stop].iter_mut().enumerate() {
        if start+position==pivot {continue;}
        if value.bit_in_limb(limb,mask) {value.bitop_assign(&other,2);}
    }
    true
}
"""


THREE_SPAN_RUNTIME = """
#[inline(always)]
fn native_three_spans(values:&mut [NativeInt], start:NativeInt, stop:NativeInt, dest:NativeInt,
                      left:NativeInt, right:NativeInt)->Option<(&mut [NativeInt], &[NativeInt], &[NativeInt])> {
    fn span(offset:NativeInt, start:usize, stop:usize, length:usize)->Option<std::ops::Range<usize>> {
        let offset=usize::try_from(offset).ok()?;
        let end=offset.checked_add(stop)?;
        if end>length {return None;}
        Some(offset+start..end)
    }
    fn read<'a>(before:&'a [NativeInt], after:&'a [NativeInt], end:usize,
                source:std::ops::Range<usize>)->Option<&'a [NativeInt]> {
        if source.end<=before.len() {before.get(source)}
        else if source.start>=end {after.get(source.start-end..source.end-end)}
        else {None}
    }
    let (start,stop)=(usize::try_from(start).ok()?,usize::try_from(stop).ok()?);
    if start>=stop {return None;}
    let dst=span(dest,start,stop,values.len())?;
    let a=span(left,start,stop,values.len())?;
    let b=span(right,start,stop,values.len())?;
    let (before,tail)=values.split_at_mut(dst.start);
    let (target,after)=tail.split_at_mut(dst.len());
    Some((target,read(before,after,dst.end,a)?,read(before,after,dst.end,b)?))
}
"""

MULTIPLY_ADD_KERNEL = """
#[inline(always)]
fn native_multiply_add_span<const REDUCE:bool>(values:&mut [NativeInt], start:NativeInt, stop:NativeInt, dest:NativeInt,
                           left:NativeInt, right:NativeInt, modulus:NativeInt, python:bool)->bool {
    if REDUCE && modulus<=0 {return false;}
    let Some((target,a,b))=native_three_spans(values,start,stop,dest,left,right) else {return false;};
    for ((z,&x),&y) in target.iter_mut().zip(a).zip(b) {
        let sum=z.wrapping_add(x.wrapping_mul(y));
        *z=if REDUCE {
            let r=sum % modulus;
            if python && r<0 {r+modulus} else {r}
        } else {sum};
    }
    true
}
"""

SCALED_ADD_KERNEL = """
#[inline(always)]
fn native_scaled_add_span(values:&mut [NativeInt], start:NativeInt, stop:NativeInt, dest:NativeInt,
                          left:NativeInt, right:NativeInt, a:NativeInt, b:NativeInt,
                          modulus:NativeInt, python:bool)->bool {
    if modulus<=0 {return false;}
    let Some((target,x,y))=native_three_spans(values,start,stop,dest,left,right) else {return false;};
    for ((z,&u),&v) in target.iter_mut().zip(x).zip(y) {
        let sum=z.wrapping_add(a.wrapping_mul(u)).wrapping_add(b.wrapping_mul(v));
        let r=sum % modulus;
        *z=if python && r<0 {r+modulus} else {r};
    }
    true
}
"""

SINGLE_SCALED_ADD_KERNEL = """
#[inline(always)]
fn native_single_scaled_add_span<const REDUCE:bool>(values:&mut [NativeInt],
             start:NativeInt, stop:NativeInt, dest:NativeInt, source:NativeInt,
             coefficient:NativeInt, modulus:NativeInt, python:bool)->bool {
    if REDUCE && modulus<=0 {return false;}
    let Some((target,source,_))=native_three_spans(values,start,stop,dest,source,source)
        else {return false;};
    for (value,&element) in target.iter_mut().zip(source) {
        let sum=value.wrapping_add(coefficient.wrapping_mul(element));
        *value=if REDUCE {
            let remainder=sum % modulus;
            if python && remainder<0 {remainder+modulus} else {remainder}
        } else {sum};
    }
    true
}
"""

COPY_KERNEL = """
#[inline(always)]
fn native_copy_span(values:&mut [NativeInt], start:NativeInt, stop:NativeInt, left:NativeInt, right:NativeInt)->bool {
    let (Ok(start),Ok(stop),Ok(left),Ok(right))=(
        usize::try_from(start),usize::try_from(stop),
        usize::try_from(left),usize::try_from(right),
    ) else {return false;};
    let (Some(dst_end),Some(src_end))=(left.checked_add(stop),right.checked_add(stop))
        else {return false;};
    if dst_end>values.len() || src_end>values.len() {return false;}
    let (dst,src)=(left+start,right+start);
    if dst>src && dst<src_end {return false;}
    values.copy_within(src..src_end,dst);
    true
}
"""


MOD_REDUCE_KERNEL = """
#[inline(always)]
fn native_mod_reduce_span(values:&mut [NativeInt], start:NativeInt, stop:NativeInt, offset:NativeInt,
                          modulus:NativeInt, python:bool)->bool {
    if modulus<=0 {return false;}
    let (Ok(start),Ok(stop),Ok(offset))=(usize::try_from(start),usize::try_from(stop),usize::try_from(offset))
        else {return false;};
    let Some(end)=offset.checked_add(stop) else {return false;};
    let Some(span)=values.get_mut(offset+start..end) else {return false;};
    for value in span {
        let r=*value % modulus;
        *value=if python && r<0 {r+modulus} else {r};
    }
    true
}
"""


ADD_SCALAR_KERNEL = """
#[inline(always)]
fn native_add_scalar_span(values:&mut [NativeInt], start:NativeInt, stop:NativeInt, offset:NativeInt,
                          delta:NativeInt)->bool {
    let (Ok(start),Ok(stop),Ok(offset))=(usize::try_from(start),usize::try_from(stop),usize::try_from(offset))
        else {return false;};
    let Some(end)=offset.checked_add(stop) else {return false;};
    let Some(begin)=offset.checked_add(start) else {return false;};
    let Some(span)=values.get_mut(begin..end) else {return false;};
    for value in span {
        *value=value.wrapping_add(delta);
    }
    true
}

#[inline(always)]
fn native_conditional_add_span(values:&mut [NativeInt], start:NativeInt, stop:NativeInt, offset:NativeInt,
                               delta:NativeInt, modulus:NativeInt)->bool {
    let (Ok(start),Ok(stop),Ok(offset))=(usize::try_from(start),usize::try_from(stop),usize::try_from(offset))
        else {return false;};
    let Some(end)=offset.checked_add(stop) else {return false;};
    let Some(begin)=offset.checked_add(start) else {return false;};
    let Some(span)=values.get_mut(begin..end) else {return false;};
    for value in span {
        let total=value.wrapping_add(delta);
        *value=if total>=modulus {total.wrapping_sub(modulus)} else {total};
    }
    true
}
"""
