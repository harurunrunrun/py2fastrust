"""Update disjoint slices of typed integer lists in native loops."""
import ast

from .native_types import ListType


def _operation(emitter,statement,induction):
    from .native_bitwise_span_loops import ZERO_OFFSET,offset,same_element

    if not isinstance(statement,ast.Assign) or len(statement.targets)!=1:
        return None
    target,rhs=statement.targets[0],statement.value
    if (not isinstance(target,ast.Subscript) or not isinstance(target.value,ast.Name)
            or offset(emitter,target.slice,induction) is not ZERO_OFFSET
            or emitter.kind(target.value)!=ListType('int')
            or not isinstance(rhs,ast.BinOp) or not isinstance(rhs.op,ast.Mod)):
        return None
    combined,divisor=rhs.left,rhs.right
    if not isinstance(combined,ast.BinOp) or not isinstance(combined.op,(ast.Add,ast.Sub)):
        return None
    old,source=combined.left,combined.right
    if isinstance(combined.op,ast.Add) and same_element(target,source):
        old,source=source,old
    if (not same_element(target,old) or not isinstance(source,ast.Subscript)
            or not ast.compare(source.value,target.value)):
        return None
    index=source.slice
    negate=isinstance(index,ast.BinOp) and isinstance(index.op,ast.Sub)
    if negate:
        if offset(emitter,index.left,induction) is not ZERO_OFFSET:
            return None
        shift=index.right
    else:
        shift=offset(emitter,index,induction)
    for value in (shift,divisor):
        if (not isinstance(value,(ast.Name,ast.Constant)) or emitter.kind(value)!='int'
                or isinstance(value,ast.Name)
                and emitter.model.resolved_name(emitter.plan,value)==induction):
            return None
    return target.value,shift,negate,divisor,isinstance(combined.op,ast.Sub)


def emit(emitter,node,source):
    from .native_arithmetic import rust
    from .native_classes import Expression
    from .native_list_access_regions import selected
    from .native_module_data import selected as direct_global

    model,plan=emitter.model,emitter.plan
    if (model.integer not in {'i64','i128'} or source.kind!='range' or node.orelse
            or not isinstance(node.target,ast.Name) or len(node.body) not in {1,2}
            or emitter.kind(node.target)!='int'):
        return None
    induction=model.resolved_name(plan,node.target)
    if (induction not in plan.locals or model.lexical.field_for(node.target) is not None
            or model.namespace.owns(plan,node.target)):
        return None
    operations=[_operation(emitter,statement,induction) for statement in node.body]
    if any(operation is None for operation in operations):
        return None
    setup=[]
    handles=[]
    borrows=[]
    checks=[]
    updates=[]
    bounds=source.code
    python=str(not rust()).lower()
    registry=getattr(model,'scalar_heap_constants',None)
    for owner,shift,negate,divisor,subtract in operations:
        selected_region=selected(emitter,owner)
        if selected_region is None:
            name=model.resolved_name(plan,owner)
            if direct_global(emitter,owner) is not None or any(emitter.list_access_regions) or any(name in getattr(emitter,attribute,{})
                       for attribute in ('owned_local_lists','owned_matrices','record_places')):
                return None
            before,handle=emitter.capture(emitter.expression(owner))
            setup.append(before)
            handles.append(handle.code)
            values=emitter.fresh()
            borrows.append(f'let mut {values}={handle.code}.borrow_mut();')
        else:
            if len(operations)!=1 or not selected_region.mutable:
                return None
            setup.append(f'let _={selected_region.checked(emitter,owner)};')
            values=selected_region.storage(True)
        before,delta=emitter.capture(emitter.expression(shift))
        setup.append(before)
        delta=emitter.number(delta)
        if negate:
            delta=f'({delta}).wrapping_neg()'
        before,value=emitter.capture(emitter.expression(divisor))
        setup.append(before)
        modulus=emitter.number(value)
        fact=None if registry is None or registry.reason is not None else registry.graph.constant(registry.expr(plan,divisor))
        if fact is not None and fact.kind=='int':
            setup.append(f'let _={modulus};')
            modulus=emitter.literal(fact.low)
        setup.append(f'if {modulus}<=0{{return Ok(false);}}')
        dest,operand=emitter.fresh(),emitter.fresh()
        checks.append(f'let Some(({dest},{operand}))=native_additive_slices(&mut {values}[..],'
                      f'{bounds}.start,{bounds}.stop,{delta})else{{return Ok(false);}};')
        updates.append(f'native_additive_update({dest},{operand},{modulus},{str(subtract).lower()},{python});')
    if len(handles)==2:
        a,b=handles
        setup.append(f'if Rc::ptr_eq(&{a},&{b}){{return Ok(false);}}')
    guard=(
        f'({bounds}.step==1&&{bounds}.start<{bounds}.stop&&(||->ClassResult<bool>{{'
        +''.join((*setup,*borrows,*checks,*updates))+'Ok(true)})().unwrap_or(false))'
    )
    model.additive_spans=True
    return guard,emitter.assign(node.target,Expression(f'({bounds}.stop-1)','int'))


RUNTIME = """
#[inline(always)]
fn native_additive_slices(values:&mut [NativeInt],start:NativeInt,stop:NativeInt,shift:NativeInt)
        ->Option<(&mut [NativeInt],&[NativeInt])> {
    let (dest_start,dest_end)=(usize::try_from(start).ok()?,usize::try_from(stop).ok()?);
    let src_start=usize::try_from(start.checked_add(shift)?).ok()?;
    let src_end=usize::try_from(stop.checked_add(shift)?).ok()?;
    if dest_end>values.len() || src_end>values.len() {return None;}
    if dest_end<=src_start {
        let (lo,hi)=values.split_at_mut(src_start);
        Some((&mut lo[dest_start..dest_end],&hi[..src_end-src_start]))
    } else if src_end<=dest_start {
        let (lo,hi)=values.split_at_mut(dest_start);
        Some((&mut hi[..dest_end-dest_start],&lo[src_start..src_end]))
    } else {
        None
    }
}
#[inline(always)]
fn native_additive_update(dest:&mut [NativeInt],src:&[NativeInt],modulus:NativeInt,subtract:bool,python:bool) {
    for (value,&other) in dest.iter_mut().zip(src) {
        let total=if subtract {value.wrapping_sub(other)} else {value.wrapping_add(other)};
        let remainder=total % modulus;
        *value=if python && remainder<0 {remainder+modulus} else {remainder};
    }
}
"""
