"""Literal-name reflection over ordinary typed source instance fields."""
import ast
from dataclasses import dataclass

from .references import BuiltinIdentity


BUILTINS={'getattr':(2,3),'hasattr':(2,),'setattr':(3,)}


@dataclass
class Access:
    operation:str
    owner:object
    name:str


def analyze(model,plan,node,environment,*,receiver=None):
    from .native_classes import ClassUnsupported,InstanceType,shape
    from .native_source_attribute_hooks import present as has_hooks
    from .native_types import EMPTY
    if not isinstance(node.func,ast.Name) or node.func.id not in BUILTINS:return None
    operation=node.func.id
    if model.builtin_identity(plan,node.func,environment)!=BuiltinIdentity(operation):return None
    if node.keywords or len(node.args) not in BUILTINS[operation]:return None
    label=node.args[1]
    if not isinstance(label,ast.Constant) or type(label.value) is not str:return None
    if receiver is None:receiver=model.expression(plan,node.args[0],environment)
    kind=shape(receiver)
    if kind is None and not model.final:return model.cell(plan,node)
    if not isinstance(kind,InstanceType):return None
    name=label.value
    owner=model.classes[kind.name]
    registry=getattr(model,'class_namespaces',None)
    if (has_hooks(model,kind) or name.startswith('__') and name.endswith('__') or name in owner.methods
            or registry is not None and registry.lookup(owner,name) is not None):
        raise ClassUnsupported(node,operation+' needs ordinary instance fields; '
                               'this member requires a descriptor, metadata, or attribute-hook protocol',
                               proof='ordinary instance field storage')
    value=model.expression(plan,node.args[2],environment) if len(node.args)==3 else None
    accesses=model.__dict__.setdefault('native_instance_attribute_calls',{})
    accesses[plan.index,id(node)]=Access(operation,owner,name)
    if operation=='setattr':
        field=model.field(owner,name,node,writing=True)
        model.contribute(field,value,node)
        return model.cell(plan,node,'none')
    if operation=='hasattr':return model.cell(plan,node,'bool')
    field=owner.fields.get(name)
    if field is None or not field.written:
        if value is not None:return model.remember(plan,node,value)
        if not model.final:return model.cell(plan,node)
        model.exceptions.require(node)
        return model.cell(plan,node,EMPTY)
    if value is None:return model.remember(plan,node,field.cell)
    result=model.cell(plan,node)
    for choice in (field.cell,value):
        if not model.namespace.contribute(result,choice,node,force=True):model.contribute(result,choice,node)
    return result


def emit(emitter,node):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression,shape
    site=getattr(emitter.model,'native_instance_attribute_calls',{}).get((emitter.plan.index,id(node)))
    if site is None:return None
    wanted=emitter.kind(node)
    before,receiver=emitter.capture(emitter.expression(node.args[0]))
    third=None
    if len(node.args)==3:
        setup,third=emitter.capture(emitter.expression(node.args[2]))
        before+=setup
    field=site.owner.fields.get(site.name)
    if field is None or not field.written:
        if site.operation=='hasattr':result='false'
        elif third is not None:result=emitter.coerce(third,wanted,node)
        else:
            message=_string(f"AttributeError: '{site.owner.node.name}' object has no attribute '{site.name}'")
            result=_error(emitter,node,wanted,message+'.to_owned()').code
    else:
        index=list(site.owner.fields).index(site.name)
        stored=shape(field.cell)
        get=f'class_get_{site.owner.index}_{index}(&({receiver.code}))'
        if site.operation=='setattr':
            reference=('field',receiver,site.owner,index,stored)
            result=emitter.store_reference(reference,third,node)+'()'
        elif site.operation=='hasattr':result=get+'.is_ok()'
        elif third is None:result=emitter.coerce(Expression(emitter.at(get,node),stored),wanted,node)
        else:
            found=emitter.coerce(Expression('value',stored),wanted,node)
            default=emitter.coerce(third,wanted,node)
            result=f'match {get}{{Ok(value)=>{found},Err(_)=>{default}}}'
    return Expression('{'+before+result+'}',wanted)
