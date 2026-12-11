"""Extract bounded integer windows without materializing a shifted magnitude."""
import ast


def split(node):
    if not isinstance(node,ast.BinOp)or not isinstance(node.op,ast.BitAnd):return None
    for shifted,mask in ((node.left,node.right),(node.right,node.left)):
        if (isinstance(shifted,ast.BinOp)and isinstance(shifted.op,ast.RShift)
                and isinstance(mask,ast.Constant)and type(mask.value)is int
                and 0<=mask.value<1<<127):
            return shifted,mask.value
    return None


def emit_unit_or(emitter,node,reference,old_kind):
    """Update a local integer with a single bit selected from a shifted word."""
    rhs=node.value
    if (emitter.model.integer!='bigint' or reference[0]!='name' or old_kind!='int'
            or not isinstance(node.op,ast.BitOr) or not isinstance(rhs,ast.BinOp)
            or not isinstance(rhs.op,ast.LShift) or emitter.kind(node.target)!='int'
            or emitter.kind(rhs.right)!='int'):
        return None
    selected=split(rhs.left)
    if selected is None or selected[1]!=1:
        return None
    from .native_module_data import _scalar_access
    if not _scalar_access(emitter.model,emitter.plan,rhs):
        return None
    target=node.target
    name=emitter.model.resolved_name(emitter.plan,target)
    if (name not in emitter.plan.locals or emitter.model.lexical.field_for(target) is not None
            or name in emitter.model.namespace.active and emitter.model.namespace.owns(emitter.plan,target)
            or emitter.model.namespace.local_kind(emitter.plan,name) not in {None,'int'}):
        return None
    from .native_classes import _string
    error=f"UnboundLocalError: cannot access local variable '{emitter.model.display_name(name)}' where it is not associated with a value"
    if emitter.model.is_module_plan(emitter.plan):
        error=f"NameError: name '{emitter.model.display_name(name)}' is not defined"
    slot=emitter.slot(name,'int')
    checked=emitter.at(f'{slot}.as_ref().ok_or_else(||{_string(error)}.to_owned())',target)
    lhs_setup,bit=emitter.capture(emitter.expression(rhs.left))
    rhs_setup,position=emitter.capture(emitter.expression(rhs.right))
    update=emitter.at(f'{slot}.as_mut().unwrap().or_shifted_bit(!{bit.code}.is_zero(),&{position.code})',rhs)
    return '{'+checked+';'+lhs_setup+rhs_setup+update+';}'


def frame(emitter,node):
    if emitter.model.integer!='bigint':return None
    selected=split(node)
    if selected is None:return None
    shifted,mask=selected
    if emitter.kind(shifted.left)!='int'or emitter.kind(shifted.right)not in {'int','bool'}:return None
    from .native import _Expression
    from .native_scalar_effects import scalar_rhs
    value=shifted.left
    if isinstance(value,ast.Subscript)and scalar_rhs(shifted.right,emitter.kind):
        setup,reference=emitter.reference(value)
        if reference[0] in {'index','list_region'} and reference[3]=='int':
            _,owner,index,_=reference
            offset=emitter.fresh()
            storage=owner.storage() if reference[0]=='list_region' else f'{owner.code}.borrow()'
            checked=emitter.at(f'class_index(&({emitter.number(index)}),{storage}.len())',value)
            more,count=emitter.capture(emitter.expression(shifted.right))
            code=emitter.at(f'{storage}[{offset}].shr_mask(&({emitter.number(count)}),{mask}_u128)',shifted)
            result=emitter.fresh()
            return _Expression('{'+setup+f'let {offset}={checked};'+more+f'let {result}={code};{result}'+'}','int')
    setup,operand=emitter.capture(emitter.expression(value))
    more,count=emitter.capture(emitter.expression(shifted.right))
    code=emitter.at(f'({operand.code}).shr_mask(&({emitter.number(count)}),{mask}_u128)',shifted)
    return _Expression('{'+setup+more+code+'}','int')


def direct(generator,node,environment):
    selected=split(node)
    if selected is None:return None
    shifted,mask=selected
    left=generator.expression(shifted.left,environment)
    count=generator.expression(shifted.right,environment)
    if left.kind!='int'or count.kind not in {'int','bool'}:return None
    from .native import _Expression
    code=generator.at(f'({left.code}).shr_mask(&({generator.number(count)}),{mask}_u128)',shifted)
    return _Expression(code,'int')
