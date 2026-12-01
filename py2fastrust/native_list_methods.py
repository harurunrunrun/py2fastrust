"""Typed sequence methods through canonical method and ordered operand plans."""
from .native import _Binding, _Expression, _Unsupported
from .native_types import EmptyType, list_type, is_maybe,deque_type


HELPERS=r'''
fn native_sequence_bound(length:usize,bound:i128)->usize {
    if bound<0 {bound.saturating_add(length as i128).max(0) as usize}
    else {bound.min(length as i128) as usize}
}
fn native_sequence_index<T,F:FnMut(&T)->bool>(values:&[T],start:i128,stop:Option<i128>,mut equal:F)->Result<usize,String> {
    let start=native_sequence_bound(values.len(),start);
    let stop=stop.map_or(values.len(),|stop|native_sequence_bound(values.len(),stop));
    for index in start..stop {if equal(&values[index]) {return Ok(index);}}
    Err("ValueError: list.index(x): x not in list".into())
}
fn native_sequence_count<T,F:FnMut(&T)->bool>(values:&[T],mut equal:F)->usize {
    values.iter().filter(|item|equal(item)).count()
}
#[inline]
fn native_sequence_pop<T>(values:&mut Vec<T>,index:i128)->Result<T,String> {
    if index==-1{return values.pop().ok_or_else(||"IndexError: pop from empty list".into());}
    let index=isize::try_from(index).map_err(|_|"OverflowError: Python int too large to convert to C ssize_t".to_owned())? as i128;
    if values.is_empty(){return Err("IndexError: pop from empty list".into());}
    let index=if index<0 {index+values.len() as i128}else{index};
    let index=usize::try_from(index).ok().filter(|index|*index<values.len())
        .ok_or_else(||"IndexError: pop index out of range".to_owned())?;
    Ok(values.remove(index))
}
'''


def _supported(kind):
    from .native_tuples import _scalar
    return isinstance(kind,EmptyType) or _scalar(kind)


def try_expression(g,node,environment):
    from .native_stream_plans import context
    from .call_semantics import CallBindingError
    from .native_sequence_plans import sequence_method
    from .native_sequence_storage import capture_owned
    from .native_sequence_methods import lower
    try:plan=context(g,environment).method(node)
    except CallBindingError as error:raise _Unsupported from error
    if plan is None:return None
    receiver=plan.receiver.captured
    method=sequence_method(receiver.kind,plan.identity.name)
    if method is None:return None
    if plan.error:
        from dataclasses import replace
        method=replace(method,error=plan.error,mutates=False)
    if deque_type(receiver.kind)and method.name in {"extend","extendleft"}:
        from .native_deques import extend
        return extend(g,node,environment,plan=plan)
    if deque_type(receiver.kind):g.has_deques=True
    else:g.has_lists=g.has_typed_lists=True
    g.register_type(receiver.kind)
    storage=capture_owned(g,receiver,plan.receiver.expression,environment,mutates=method.mutates)
    lines=list(storage.setup)
    bound={}
    sort_key=None
    depth=len(g.iterating_lists)
    g.iterating_lists.extend(storage.forbidden_owners)
    try:
        for operand in plan.invocation.explicit_order:
            if method.name=="sort"and operand.parameter=="key":
                from .native_callbacks import prepare
                prepared=prepare(g,operand.expression,environment)
                if prepared is not None:
                    setup,sort_key=prepared
                    lines.extend(setup)
                    continue
                from .references import BuiltinIdentity,callable_reference
                import ast
                if isinstance(operand.expression,ast.Name):
                    reference=callable_reference(g,operand.expression,environment)
                    if getattr(reference,"_native_reference",False):
                        sort_key=operand.expression
                        continue
                value=g.expression(operand.expression,environment)
                if value.kind!="none":
                    raise _Unsupported("this list.sort key is neither None nor a resolved native callable reference; capturing and invoking this callable value once per element is not implemented",node=operand.expression,operation="list.sort key",types=(("key",value.kind),),proof="stable key-callable identity and once-per-element evaluation")
            else:value=g.expression(operand.expression,environment)
            if method.name=="sort"and operand.parameter=="reverse":
                from .native_sequence_storage import deferred_truth
                deferred=deferred_truth(g,value,operand.expression,environment)
                if deferred is not None:
                    setup,truth_value,owners=deferred
                    lines.extend(setup)
                    bound[operand.parameter]=truth_value
                    g.iterating_lists.extend(owners)
                    continue
            temporary=g.temporary()
            bound[operand.parameter]=_capture_operand(g,lines,temporary,value,method.name=="extend")
    finally:
        del g.iterating_lists[depth:]
    _record_mutation(g,storage,method,receiver,environment)
    result=lower(g,storage,method,bound,node,environment,sort_key=sort_key)
    captured=g.temporary()
    return _Expression("{"+" ".join(lines)+f"let {captured}={result.code};{captured}"+"}",result.kind)


def _record_mutation(g,storage,method,receiver,environment):
    if method.mutates and storage.mutation_binding is not None:
        g.expression_mutations.append(storage.mutation_binding)
    if method.mutates and storage.binding_name is not None:
        name=storage.binding_name
        if name not in environment:
            # An implicit module list read inside a narrowed read environment
            # keeps its unknown length; record the mutation on its binding.
            binding=getattr(g,"implicit_bindings",{}).get(name)
            if binding is None:raise _Unsupported
            g.expression_mutations.append(binding)
            return
        binding=environment[name]
        g.expression_mutations.append(binding)
        if not is_maybe(binding.kind):
            length=getattr(binding.info,"length",None)
            if method.name=="clear":length=0
            elif method.name in {"append","insert"}:length=None if length is None else length+1
            elif method.name in {"pop","remove"}:length=None if length is None else max(0,length-1)
            elif method.name=="extend":length=None
            g.update_info(environment,name,g.binding(_Expression("",receiver.kind,length=length)))


def augmented_extend(g,node,environment):
    """Lower ``name += value`` on a list as in-place ``list.__iadd__``.

    The target is loaded before the value. ``list.__iadd__`` extends the same
    object and returns it, so rebinding the name preserves every alias.
    """
    import ast
    from .native_nested_lists import kind_for
    from .native_sequence_plans import sequence_method
    from .native_sequence_storage import capture_owned
    from .native_sequence_methods import lower
    if not(isinstance(node,ast.AugAssign)and isinstance(node.op,ast.Add)and isinstance(node.target,ast.Name)):
        return None
    kind=kind_for(g,node.target,environment)
    if not list_type(kind)or deque_type(kind):return None
    receiver=g.expression(node.target,environment)
    method=sequence_method(receiver.kind,"extend")
    if method is None:return None
    g.has_lists=g.has_typed_lists=True
    g.register_type(receiver.kind)
    storage=capture_owned(g,receiver,node.target,environment,mutates=True)
    lines=list(storage.setup)
    depth=len(g.iterating_lists)
    g.iterating_lists.extend(storage.forbidden_owners)
    try:value=g.expression(node.value,environment)
    finally:del g.iterating_lists[depth:]
    bound=_capture_operand(g,lines,g.temporary(),value,True)
    _record_mutation(g,storage,method,receiver,environment)
    result=lower(g,storage,method,{"iterable":bound},node,environment)
    return "{"+" ".join(lines)+result.code+";}",environment


def _capture_operand(g,lines,temporary,value,borrow_list):
    """Capture one explicit operand after its evaluation, before any borrow.

    A borrowed list operand may be a slice argument or a shared handle, whose
    clone is not an owned vector. Extending reads it immediately afterwards,
    so keeping a reference observes the same contents as Python.
    """
    if borrow_list and not value.owned and list_type(value.kind):
        lines.append(f"let {temporary}=&({value.code});")
        return _Expression(temporary,value.kind,owned=False)
    code=f"({value.code}).clone()"if not value.owned else value.code
    lines.append(f"let {temporary}={code};")
    return _Expression(temporary,value.kind)
