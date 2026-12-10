"""Invoke non-data source descriptors retained in typed class namespaces."""
from dataclasses import dataclass

from .call_semantics import Argument, CallArguments


@dataclass
class Read:
    member:object
    callback:object


def candidate(model,value):
    from .native_instance_calls import defines_slot
    from .native_types import alternatives
    return any(defines_slot(model,part,'__get__') for part in alternatives(value))


def analyze(namespace,plan,node,descriptor,receiver,owner,environment):
    from .native_aot_callables import analyze_values
    from .native_classes import Cell,ClassUnsupported,Environment,shape
    from .native_guard_flow import AnalysisPending
    from .native_instance_calls import defines_slot,slot_member
    from .native_module_linking import ClassReferenceType
    from .native_types import alternatives
    model=namespace.model
    kind=shape(descriptor)
    from .native_partial import PartialMethod,bind_descriptor
    if any(isinstance(part,PartialMethod) for part in alternatives(kind)):
        if not isinstance(kind,PartialMethod):
            raise ClassUnsupported(node,'this class attribute can mix partialmethod with other stored types',
                                   proof='single partialmethod descriptor representation')
        return bind_descriptor(model,plan,node,kind,receiver,owner)
    if not candidate(model,kind):return None
    if len(alternatives(kind))!=1 or not defines_slot(model,kind,'__get__'):
        raise ClassUnsupported(node,'this class attribute can mix source descriptors with other stored types',
                               proof='single source descriptor representation')
    member=slot_member(model,kind,'__get__',node)
    class_reference=model.cell_for_kind(ClassReferenceType(owner.index))
    instance=receiver if receiver is not None else Cell('none')
    field=owner.fields.get(model.resolved_name(plan,node)) if receiver is not None else None
    shadowed=field is not None and field.written
    inside=Environment(environment) if shadowed else environment
    arguments=CallArguments((Argument(node.value),Argument(node.value),Argument(node)),())
    callback=analyze_values(model.callable_cells,plan,node,namespace.field(member,node),
                            arguments,[descriptor,instance,class_reference],[],inside,
                            identity=('native_descriptor_read',owner.index,member.owner.index))
    if shape(callback.result) is None:
        if not model.final:raise AnalysisPending()
        raise ClassUnsupported(node,'source __get__ returned an unresolved value',
                               proof='typed descriptor result')
    if shadowed:
        model.replace_environment(environment,model.join(environment,inside,node,'source_descriptor_fallback'))
    if not hasattr(model,'native_source_descriptor_reads'):
        model.native_source_descriptor_reads={}
        from .native_callback_effects import register
        register(model,lambda plan,node:any(key[:2]==(plan.index,id(node)) for key in model.native_source_descriptor_reads))
    model.native_source_descriptor_reads[plan.index,id(node),owner.index]=Read(member,callback)
    return callback.result


def emit(namespace,emitter,node,descriptor,instance,owner):
    from .native_aot_callables import emit_values
    from .native_class_binding_contexts import CapturedClassContext
    from .native_classes import Expression,shape
    from .native_module_linking import ClassReferenceType
    from .native_partial import emit_descriptor
    partial=getattr(emitter.model,'bound_partialmethod_sites',{}).get(
        (emitter.plan.index,id(node),owner.kind.definition))
    if partial is not None:return emit_descriptor(emitter,descriptor,instance,partial)
    record=getattr(emitter.model,'native_source_descriptor_reads',{}).get(
        (emitter.plan.index,id(node),owner.kind.definition))
    if record is None:return descriptor
    before,value=emitter.capture(descriptor)
    reference=emitter.fresh()
    before+=f'let {reference}={{({value.code}).borrow().class_definition.clone()}};'
    context=Expression(reference,ClassReferenceType(record.member.owner.index))
    load=namespace.emit_get(emitter,node,context,record.member)
    setup,function=emitter.capture(load)
    result=emit_values(emitter,node,record.callback,function,[value,instance,owner],[],
                       shape(record.callback.result),
                       captured_class_context=CapturedClassContext(record.member,context))
    return Expression('{'+before+setup+result.code+'}',result.kind)
