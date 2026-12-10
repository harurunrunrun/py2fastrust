"""Typed source-instance attribute lookup hooks at original access sites."""
import ast
from dataclasses import dataclass

from .call_semantics import Argument, CallArguments


SLOTS=frozenset({'__getattr__','__getattribute__'})


@dataclass
class Hook:
    member:object
    callback:object
    field:object=None


def present(model,kind):
    from .native_instance_calls import defines_slot
    return any(defines_slot(model,kind,slot) for slot in SLOTS)


def _sites(model):
    if not hasattr(model,'source_attribute_hooks'):
        model.source_attribute_hooks={}
        from .native_callback_effects import register
        register(model,lambda plan,node:(plan.index,id(node)) in model.source_attribute_hooks)
    return model.source_attribute_hooks


def analyze(model,plan,node,receiver,environment):
    from .native_aot_callables import analyze_values
    from .native_classes import ClassUnsupported,Environment,shape
    from .native_guard_flow import AnalysisPending
    from .native_instance_calls import defines_slot,slot_member
    from .native_types import alternatives
    kind=shape(receiver)
    choices=alternatives(kind)
    if not any(present(model,part) for part in choices):return None
    if len(choices)!=1:
        raise ClassUnsupported(node,'source attribute hooks need per-instance lookup across these receiver alternatives',
                               proof='one source attribute-hook receiver')
    owner=model.classes[kind.name]
    if isinstance(model.unit.parents.get(id(node)),ast.AugAssign) and isinstance(node.ctx,ast.Store):
        raise ClassUnsupported(node,'augmented assignment through source attribute hooks needs a shared load/store reference',
                               proof='retained attribute-hook augmented assignment reference')
    if node.attr=='__dict__':
        raise ClassUnsupported(node,'source attribute hooks for an exposed instance dictionary require its live metadata protocol',
                               proof='instance dictionary attribute-hook result')
    intercept=defines_slot(model,kind,'__getattribute__')
    fallback=defines_slot(model,kind,'__getattr__')
    if intercept and fallback:
        raise ClassUnsupported(node,'combined __getattribute__ and __getattr__ need exception-sensitive fallback between both source hooks',
                               proof='attribute-hook exception fallback')
    slot='__getattribute__' if intercept else '__getattr__'
    name=model.resolved_name(plan,node)
    namespace=model.class_namespaces
    field=None
    if fallback:
        if name.startswith('__') and name.endswith('__'):
            raise ClassUnsupported(node,'__getattr__ following default special-attribute lookup needs the '
                                   'builtin descriptor and metadata protocols',
                                   proof='default special attribute before __getattr__')
        declared=namespace.lookup(owner,name)
        if declared is not None:
            if (declared.plan is not None and declared.descriptor=='function' and
                    not getattr(declared,'source_binding_deleted',False)):
                return None
            raise ClassUnsupported(node,'__getattr__ can follow a failing class attribute or descriptor; '
                                   'that descriptor fallback is not implemented',
                                   proof='ordinary instance field lookup before __getattr__')
        field=owner.fields.get(name)
        if field is not None and not field.written:field=None
    member=slot_member(model,kind,slot,node)
    if member.plan.node is plan.node and member.name=='__getattribute__':
        raise ClassUnsupported(node,'access from __getattribute__ needs reentrant source attribute-hook dispatch',
                               proof='nonrecursive source attribute hook')
    inside=Environment(environment) if field is not None else environment
    callback=analyze_values(model.callable_cells,plan,node,namespace.field(member,node),
        CallArguments((Argument(node.value),Argument(node)),()),[receiver,model.cell_for_kind('str')],[],inside,
        identity=('source_attribute_hook',slot,kind))
    if shape(callback.result) is None:
        if not model.final:raise AnalysisPending()
        raise ClassUnsupported(node,'the source '+slot+' result representation remains unresolved',
                               proof='resolved source attribute-hook result')
    result=callback.result
    if field is not None:
        result=model.cell(plan,node,identity=('source_attribute_result',slot,kind))
        for value in (field.cell,callback.result):
            if not model.namespace.contribute(result,value,node,force=True):model.contribute(result,value,node)
        model.replace_environment(environment,model.join(environment,inside,node,'source_attribute_hook'))
    _sites(model)[(plan.index,id(node))]=Hook(member,callback,field)
    return model.remember(plan,node,result)


def emit(emitter,node,wanted):
    from .native import _string
    from .native_aot_callables import emit_values
    from .native_class_binding_contexts import CapturedClassContext
    from .native_classes import Expression,shape
    from .native_module_linking import ClassReferenceType
    site=getattr(emitter.model,'source_attribute_hooks',{}).get((emitter.plan.index,id(node)))
    if site is None:return None
    before,owner=emitter.capture(emitter.expression(node.value))
    match=emitter.fresh()
    setup=f'let {match}={{({owner.code}).borrow().class_definition.clone()}};'
    context=Expression(match,ClassReferenceType(site.member.owner.index))
    load=emitter.model.class_namespaces.emit_get(emitter,node,context,site.member)
    start,function=emitter.capture(load)
    label=_string(emitter.model.resolved_name(emitter.plan,node))
    value=Expression(f'NativeText::from({label})','str')
    call=emit_values(emitter,node,site.callback,function,[owner,value],[],wanted,
                     captured_class_context=CapturedClassContext(site.member,context))
    hook='{'+setup+start+call.code+'}'
    if site.field is not None:
        owner_layout=emitter.model.classes[owner.kind.name]
        index=list(owner_layout.fields).index(site.field.name)
        field=Expression('field',shape(site.field.cell))
        old=emitter.fresh()
        before+=f'let {old}=class_get_{owner_layout.index}_{index}(&({owner.code}));'
        hook=f'match {old}{{Ok(field)=>{emitter.coerce(field,wanted,node)},Err(_)=>{hook}}}'
    return Expression('{'+before+hook+'}',wanted)
