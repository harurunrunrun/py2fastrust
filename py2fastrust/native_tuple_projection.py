"""Project a stable builtin tuple local without cloning unrelated fields."""
import ast

from .native_types import ListType,NamedTupleType,TupleSequenceType,TupleType,alternatives
from .native_scalar_effects import SCALARS


def _list_tuple_kind(emitter,inner):
    from .native_classes import shape

    def kind(expression):
        cell=emitter.model.records.get((emitter.plan.index,id(expression)))
        return None if cell is None else shape(cell)

    owner_kind=kind(inner.value)
    if type(owner_kind) is not ListType:
        return None
    stored=owner_kind.element
    if (stored!=kind(inner) or not all(
            type(branch) in {TupleType,TupleSequenceType} for branch in alternatives(stored))):
        return None
    if kind(inner.slice) not in {'int','bool','int_bool'}:
        return None
    return stored


def _borrow_item(emitter,inner):
    if isinstance(inner.value,ast.Name):
        name=emitter.model.resolved_name(emitter.plan,inner.value)
        lease=getattr(emitter,'readonly_row_leases',{}).get(name)
        if lease is not None:
            from .native_classes import _string
            shown=emitter.model.display_name(name)
            message=_string(f"NameError: name '{shown}' is not defined")
            checked=emitter.at(f'{lease}.as_ref().ok_or_else(||{message}.to_owned())',inner.value)
            setup,index=emitter.capture(emitter.expression(inner.slice))
            values,keep=emitter.fresh(),emitter.fresh()
            get=emitter.at(f'class_slice_get(&{values},&({emitter.number(index)}))',inner)
            return f'let {values}={checked};{setup}let {keep}={get};',keep
    setup,reference=emitter.reference(inner)
    if reference[0]!='index':
        return None
    _,owner,index,_=reference
    guard,keep=emitter.fresh(),emitter.fresh()
    get=emitter.at(f'class_slice_get(&{guard},&({emitter.number(index)}))',inner)
    return setup+f'let {guard}={owner.code}.borrow();let {keep}={get};',keep


def read_list_item(emitter,node):
    """Read a tuple field directly through a short, callback-free list borrow."""
    if not isinstance(node,ast.Subscript) or not isinstance(node.value,ast.Subscript):
        return None
    from .native_classes import Expression,shape
    from .native_unions import project
    from .native_union_sequences import constant_index,emit_subscript

    offset=constant_index(emitter.model,node.slice)
    record=emitter.model.records.get((emitter.plan.index,id(node)))
    if offset is None or record is None or shape(record) not in SCALARS:
        return None
    inner=node.value
    stored=_list_tuple_kind(emitter,inner)
    borrowed=_borrow_item(emitter,inner) if stored is not None else None
    if borrowed is None:
        return None
    setup,keep=borrowed
    wanted=shape(record)
    item_index=Expression(emitter.literal(int(offset)),'int',int(offset))

    def field(kind,code):
        return emit_subscript(emitter,node,Expression(f'({code})',kind),item_index,wanted).code

    loaded=project(stored,keep,field)
    return Expression('{'+setup+loaded+'}',wanted)


def unpack_list_item(emitter,node):
    """Snapshot tuple scalars from the list, releasing its borrow before assignment."""
    if (len(node.targets)!=1 or not isinstance(node.targets[0],(ast.Tuple,ast.List))
            or not isinstance(node.value,ast.Subscript)):
        return None
    target,inner=node.targets[0],node.value
    if not target.elts or not all(isinstance(child,ast.Name) for child in target.elts):
        return None
    stored=_list_tuple_kind(emitter,inner)
    if stored is None:
        return None
    for variant in alternatives(stored):
        fields=variant.fields if type(variant) is TupleType else (variant.element,)
        if not all(field in SCALARS for field in fields):
            return None
    from .native_classes import Expression
    from .native_types import tuple_code
    from .native_unions import project

    fields=[emitter.kind(child) for child in target.elts]
    if not all(field in SCALARS for field in fields):
        return None
    borrowed=_borrow_item(emitter,inner)
    if borrowed is None:
        return None
    setup,keep=borrowed
    expected=len(fields)

    def branch(variant,code):
        if type(variant) is TupleSequenceType:
            source=f'({code}).as_slice()'
            members=[(f'{source}[{i}]',variant.element) for i in range(expected)]
            length=f'{source}.len()'
        else:
            members=[(f'({code}).{i}',kind) for i,kind in enumerate(variant.fields)]
            length=str(len(members))
        checked=emitter.at(f'class_unpack_length({length},{expected})',target)
        if len(members)!=expected:
            return '{'+checked+';unreachable!()}'
        values=[emitter.coerce(Expression(member+'.clone()',kind),field,child)
                for (member,kind),field,child in zip(members,fields,target.elts)]
        return '{'+checked+';'+tuple_code(values)+'}'

    names=[emitter.fresh() for _ in fields]
    extracted=project(stored,keep,branch)
    assign=''.join(emitter.assign(child,Expression(name,kind))
                   for child,name,kind in zip(target.elts,names,fields))
    return f'let {tuple_code(names)}={{{setup}{extracted}}};'+assign


def readonly_global_rows(emitter):
    """Hold read-only leases during functions with only closed scalar operations."""
    from .native_class_calls import synchronous
    from .native_classes import shape
    from .native_scalar_effects import scalar_rhs
    from .native_union_sequences import constant_index

    model,plan=emitter.model,emitter.plan
    if (not isinstance(plan.node,ast.FunctionDef) or getattr(model,'unit',None) is None
            or model.namespace.globals_observed or not synchronous(model,plan)):
        return ''
    roots={}
    globals_=dict(model.namespace.fields())

    def kind(node):
        cell=model.records.get((plan.index,id(node)))
        return None if cell is None else shape(cell)

    def scalar(node):
        return scalar_rhs(node,kind,read=field)

    def list_item(node):
        if not isinstance(node,ast.Subscript) or not isinstance(node.value,ast.Name):
            return False
        stored=_list_tuple_kind(emitter,node)
        if stored is None or not scalar(node.slice):
            return False
        name=model.resolved_name(plan,node.value)
        if not model.namespace.owns(plan,node.value) or globals_.get(name)!=kind(node.value):
            return False
        for variant in alternatives(stored):
            fields=variant.fields if type(variant) is TupleType else (variant.element,)
            if not all(member in SCALARS for member in fields):
                return False
        roots[name]=model.namespace.index(name)
        return True

    def field(node):
        return constant_index(model,node.slice) is not None and list_item(node.value)

    def local(node):
        return (isinstance(node,ast.Name) and kind(node) in SCALARS
                and not model.namespace.owns(plan,node) and model.lexical.field_for(node) is None)

    def closed(node):
        if isinstance(node,ast.Assign) and len(node.targets)==1:
            target=node.targets[0]
            if isinstance(target,(ast.Tuple,ast.List)):
                value=node.value
                return all(local(child) for child in target.elts) and (
                    list_item(value) or isinstance(value,(ast.Tuple,ast.List))
                    and len(value.elts)==len(target.elts) and all(scalar(member) for member in value.elts))
            return local(target) and scalar(node.value)
        if isinstance(node,ast.If):
            return scalar(node.test) and all(closed(child) for child in (*node.body,*node.orelse))
        return (isinstance(node,ast.Pass) or isinstance(node,ast.Return)
                and node.value is not None and scalar(node.value))

    if not all(closed(statement) for statement in plan.node.body) or not roots:
        return ''
    namespace=emitter.fresh()
    emitter.readonly_row_leases={name:emitter.fresh() for name in roots}
    leases=''.join(f'let {emitter.readonly_row_leases[name]}={namespace}.value_{index}.as_ref().map(|owner|owner.borrow());'
                   for name,index in roots.items())
    return f'let {namespace}=class_scope.globals.borrow();'+leases


def read(emitter,node):
    if not isinstance(node,ast.Subscript):return None
    if(getattr(emitter,'logical_binding_scope',None)is not None
            or getattr(emitter,'comprehension_bindings',None)):
        return None
    chain=[];root=node
    while isinstance(root,ast.Subscript):
        if not isinstance(root.slice,ast.Constant)or type(root.slice.value)is not int:return None
        chain.append(root)
        root=root.value
    if not isinstance(root,ast.Name):return None
    model=emitter.model;unit=model.unit
    if unit is None or model.is_module_plan(emitter.plan):return None
    binding=model.namespace.owners.get(unit.ordinal(root))
    if(binding is None or unit.scopes[binding.owner].kind!='function'
            or binding.owner!=unit.scope_for(emitter.plan.node).ordinal):
        return None
    if model.lexical.field_for(root)is not None or model.namespace.owns(emitter.plan,root):return None
    name=model.resolved_name(emitter.plan,root)
    if name not in emitter.plan.locals:return None
    kind=emitter.kind(root)
    if type(kind)is not TupleType:return None
    stored=model.namespace.local_kind(emitter.plan,name)
    if stored is not None and stored!=kind:return None
    slot=emitter.slots.get((name,kind))
    if slot is None:return None
    path=[];current=kind
    for step in reversed(chain):
        if type(current)is not TupleType:return None
        offset=step.slice.value
        if not -len(current.fields)<=offset<len(current.fields):return None
        offset%=len(current.fields)
        current=current.fields[offset]
        if current!=emitter.kind(step)or isinstance(current,NamedTupleType):return None
        path.append(str(offset))
    from .native import _string
    from .native_classes import Expression
    message=f"UnboundLocalError: cannot access local variable '{model.display_name(name)}' where it is not associated with a value"
    reference=emitter.fresh()
    from .native_primitive_parameter_places import reference as parameter_reference
    direct=parameter_reference(emitter,root)
    checked=direct if direct is not None else emitter.at(f'{slot}.as_ref().ok_or_else(||{_string(message)}.to_owned())',root)
    # This short block returns an owned selected leaf; no borrow survives into
    # another argument, callback, or binding replacement.
    return Expression('{let '+reference+'='+checked+';('+reference+'.'+'.'.join(path)+').clone()}',current)
