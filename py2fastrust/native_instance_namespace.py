"""Live lookup through the default namespace of native source instances."""
import ast
from dataclasses import dataclass

from .references import BuiltinIdentity


@dataclass(frozen=True)
class InstanceNamespace:
    owner: object
    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_python_type_name = 'dict'

    @property
    def _native_kind_tag(self):
        return 'native_instance_namespace_' + self.owner.name


def _sites(model, name):
    return model.__dict__.setdefault(name, {})


def analyze_call(model, plan, node, environment):
    from .native_class_inheritance import _ancestors
    from .native_class_slots import missing_slot
    from .native_classes import ClassUnsupported, InstanceType, shape
    from .native_types import EMPTY

    function = node.func
    if (not isinstance(function,ast.Name) or function.id != 'vars'
            or model.builtin_identity(plan,function,environment) != BuiltinIdentity('vars')
            or len(node.args) != 1 or node.keywords or isinstance(node.args[0],ast.Starred)):
        return None
    kind = shape(model.expression(plan,node.args[0],environment))
    if kind is None and not model.final:
        return model.cell(plan,node)
    if not isinstance(kind,InstanceType):
        return None
    owner = model.classes[kind.name]
    registry = getattr(model,'class_namespaces',None)
    if registry is not None and any(registry.lookup(owner,attr) is not None
                                    for attr in ('__getattribute__','__getattr__','__dict__')):
        raise ClassUnsupported(node,'vars(instance) needs the source attribute hook for its __dict__ lookup',
                               proof='default source instance namespace')
    slots = getattr(model,'class_slots',{})
    if not model.final and any(
            declaration.node not in slots and any(
                _declares_slots(statement) for statement in declaration.node.body)
            for declaration in (owner,*_ancestors(owner))):
        return model.cell(plan,node)
    has_dict = not missing_slot(model,owner,'__dict__')
    _sites(model,'instance_namespace_calls')[(plan.index,id(node))] = has_dict
    if not has_dict:
        model.exceptions.require(node)
        return model.cell(plan,node,EMPTY)
    return model.cell(plan,node,InstanceNamespace(kind))


def _declares_slots(statement):
    targets = (statement.targets if isinstance(statement,ast.Assign)
               else (statement.target,) if isinstance(statement,ast.AnnAssign) and statement.value is not None
               else ())
    return any(isinstance(target,ast.Name) and target.id == '__slots__' for target in targets)


def emit_call(emitter, node):
    from .native_class_builtins import _error
    from .native_classes import Expression

    key=emitter.plan.index,id(node)
    has_dict=getattr(emitter.model,'instance_namespace_calls',{}).get(key)
    if has_dict is None:
        return None
    value=emitter.expression(node.args[0])
    wanted=emitter.kind(node)
    if has_dict:
        return Expression(value.code,wanted)
    error=_error(emitter,node,wanted,'"TypeError: vars() argument must have __dict__ attribute".to_owned()')
    return Expression('{let _='+value.code+';'+error.code+'}',wanted)


def analyze_get(model,plan,node,owner):
    from .native_classes import ClassUnsupported, shape
    from .native_types import EMPTY

    kind=shape(owner)
    if not isinstance(kind,InstanceNamespace):
        return None
    if not isinstance(node.slice,ast.Constant) or not isinstance(node.slice.value,str):
        raise ClassUnsupported(node,'instance namespace lookup needs a literal field key on this typed view',
                               proof='instance dictionary field selection')
    definition=model.classes[kind.owner.name]
    name=node.slice.value
    field=definition.fields.get(name)
    _sites(model,'instance_namespace_gets')[(plan.index,id(node))] = name
    model.exceptions.require(node)
    if field is None:
        return model.cell(plan,node,EMPTY) if model.final else model.cell(plan,node)
    return model.remember(plan,node,field.cell)


def emit_get(emitter,node,wanted):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression,shape
    from .native_copy_scalar_fields import load

    name=getattr(emitter.model,'instance_namespace_gets',{}).get((emitter.plan.index,id(node)))
    if name is None:
        return None
    owner=emitter.expression(node.value)
    definition=emitter.model.classes[owner.kind.owner.name]
    field=definition.fields.get(name)
    message=_string('KeyError: '+repr(name))+'.to_owned()'
    if field is None:
        failure=_error(emitter,node,wanted,message)
        return Expression('{let _='+owner.code+';'+failure.code+'}',wanted)
    setup,held=emitter.capture(owner)
    index=list(definition.fields).index(name)
    retrieved=load(emitter.model,definition,held.code,index)
    value=emitter.at(f'{retrieved}.ok_or_else(||{message})',node)
    saved=emitter.fresh()
    return Expression('{'+setup+f'let {saved}={value};'+emitter.coerce(Expression(saved,shape(field.cell)),wanted,node)+'}',wanted)
