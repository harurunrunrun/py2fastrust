"""Canonical source __iter__ calls return their original typed cursor handles."""
from dataclasses import dataclass

from .call_semantics import Argument,CallArguments


@dataclass
class IterationSite:
    member:object
    callback:object


def _has_iter(model,kind):
    from .native_instance_calls import defines_slot
    return defines_slot(model,kind,'__iter__')


def has_protocol(model,kind):
    from .native_source_sequences import has_protocol as has_sequence
    return _has_iter(model,kind) or has_sequence(model,kind)


def sites(registry):
    if not hasattr(registry,'source_protocol_sites'):
        registry.source_protocol_sites={}
        from .native_callback_effects import register
        register(registry.model,lambda plan,node:any(key[:2]==(plan.index,id(node))for key in registry.source_protocol_sites))
    return registry.source_protocol_sites


def analyze(registry,plan,node,value,environment,*,identity=None):
    from .native_classes import ClassUnsupported,shape
    from .native_guard_flow import AnalysisPending
    from .native_class_iterators import iterator_kind
    from .native_finite_cursors import members
    from .native_aot_callables import analyze_values
    model=registry.model;kind=shape(value)
    if not _has_iter(model,kind):
        from .native_source_sequences import analyze as sequence
        return sequence(registry,plan,node,value,identity)
    key=plan.index,id(node),kind,identity
    if environment is None:
        site=sites(registry).get(key)
        if site is None:
            raise ClassUnsupported(node,'source __iter__ construction needs its original argument-evaluation environment; this implicit iterable consumer has not implemented that protocol call boundary',proof='source __iter__ construction effects')
    else:
        owner=model.classes[kind.name];namespace=getattr(model,'class_namespaces',None)
        if namespace is None:
            raise ClassUnsupported(node,'source __iter__ needs its canonical retained class namespace and method identity',proof='source iteration method identity')
        member=namespace.member(owner,'__iter__')
        if member.descriptor!='function':
            raise ClassUnsupported(node,'source __iter__ uses a nonfunction descriptor; implicit iteration through staticmethod/classmethod or custom descriptors is not implemented',proof='source __iter__ descriptor binding')
        namespace.observe_method(member,node)
        callback=analyze_values(model.callable_cells,plan,node,member.function_cell,
            CallArguments((Argument(node),),()),[value],[],environment,
            identity=('source_iter_protocol',kind,identity))
        site=IterationSite(member,callback);sites(registry)[key]=site
    returned=shape(site.callback.result)
    if returned is None:
        if not model.final:raise AnalysisPending()
        raise ClassUnsupported(node,'source __iter__ return storage is unresolved after source-method analysis',proof='resolved source __iter__ cursor')
    if _next_protocol(model,returned):
        return _next_record(registry,plan,node,kind,returned,environment,identity=identity).kind
    if not(iterator_kind(returned)or members(registry,returned)):
        raise ClassUnsupported(node,'source __iter__ must return a registered native iterator; this return value needs noniterator TypeError handling or an unimplemented user __next__ protocol',types=(('__iter__ return',returned),),proof='registered source __iter__ result protocol')
    return returned


def construct(registry,emitter,node,source,*,identity=None):
    from .native_classes import Expression,shape,ClassUnsupported
    from .native_module_linking import ClassReferenceType
    from .native_class_binding_contexts import CapturedClassContext
    from .native_aot_callables import emit_values
    if not _has_iter(registry.model,source.kind):
        from .native_source_sequences import construct as sequence
        return sequence(registry,emitter,node,source,identity)
    site=sites(registry).get((emitter.plan.index,id(node),source.kind,identity))
    if site is None:
        raise ClassUnsupported(node,'source __iter__ construction has no matching original analyzed iteration site',proof='source iteration effect/lookup site')
    setup,owner=emitter.capture(source);reference=emitter.fresh()
    setup+='let '+reference+'={'+owner.code+'.borrow().class_definition.clone()};'
    context=Expression(reference,ClassReferenceType(site.member.owner.index))
    function=registry.model.class_namespaces.emit_get(emitter,node,context,site.member)
    before,function=emitter.capture(function);setup+=before
    result=emit_values(emitter,node,site.callback,function,[owner],[],shape(site.callback.result),
        captured_class_context=CapturedClassContext(site.member,context))
    record=registry.sites.get((emitter.plan.index,id(node),'source_next',_cursor_owner(source.kind, identity)))
    if record is not None and _next_protocol(registry.model,result.kind):
        # The __iter__ result drives a typed pull state that calls its __next__.
        record.emitted=True
        return Expression('{'+setup+'Rc::new(RefCell::new(ClassIteratorState_'+str(record.index)+'{source:'+result.code+'}))}',record.kind)
    return Expression('{'+setup+result.code+'}',result.kind)


def _next_protocol(model,kind):
    from .native_instance_calls import defines_slot
    return defines_slot(model,kind,'__next__')


def _cursor_owner(kind, identity):
    return kind if identity is None else (kind, identity)


def _next_record(registry,plan,node,owner_kind,instance_kind,environment,*,identity=None):
    """Iteration over an __iter__ result that defines __next__ (StopIteration ends it)."""
    from .native_classes import ClassUnsupported
    from .native_instance_calls import slot_member
    from .native_aot_callables import analyze_values
    from .native_iterator_hints import ABSENT
    model=registry.model
    record=registry._record(plan,node,'source_next',_cursor_owner(owner_kind, identity))
    record.adapter=SourceNextState;record.instance_kind=instance_kind;record.hint_protocol=ABSENT
    if environment is not None:
        member=slot_member(model,instance_kind,'__next__',node)
        callback=analyze_values(model.callable_cells,plan,node,member.function_cell,CallArguments((Argument(node),),()),
                                [model.cell_for_kind(instance_kind)],[],environment,identity=('source_next_protocol',instance_kind,identity))
        record.next_site=IterationSite(member,callback)
        registry._contribute(record.element,callback.result,node)
    elif getattr(record,'next_site',None)is None:
        raise ClassUnsupported(node,'source __next__ iteration needs its original analyzed call site',proof='source __next__ protocol site')
    return record


class SourceNextState:
    @staticmethod
    def owned(record):return (record.instance_kind,)

    @staticmethod
    def demand(registry,plan,node,record,environment,active):return record.element

    @staticmethod
    def may_call(registry,record,seen):return True

    @staticmethod
    def fields(emitter,record):return 'source:'+emitter.rust_type(record.instance_kind)

    @staticmethod
    def pull(registry,emitter,node,value,active):
        from .native_classes import Expression,shape
        from .native_module_linking import ClassReferenceType
        from .native_class_binding_contexts import CapturedClassContext
        from .native_aot_callables import emit_values
        from .native_class_calls import body_synchronous
        record=value.kind.record;site=record.next_site;kind=shape(record.element)
        instance,reference,outcome,error=(emitter.fresh()for _ in range(4))
        setup='let '+instance+'={'+value.code+'.borrow().source.clone()};let '+reference+'={'+instance+'.borrow().class_definition.clone()};'
        context=Expression(reference,ClassReferenceType(site.member.owner.index))
        before,function=emitter.capture(registry.model.class_namespaces.emit_get(emitter,node,context,site.member))
        result=emit_values(emitter,node,site.callback,function,[Expression(instance+'.clone()',record.instance_kind)],[],kind,
                           captured_class_context=CapturedClassContext(site.member,context))
        flow='ClassResult<'+emitter.rust_type(kind)+'>'
        body='Ok('+result.code+')'
        call=('(||->'+flow+'{'+body+'})()'if body_synchronous(emitter.model,emitter.plan)else'(async{'+body+'}).await')
        # StopIteration from __next__ ends the iteration; other errors propagate.
        from .native_exception_values import is_stop
        stop=is_stop(emitter,error)if emitter.model.exceptions.used else error+'.message.split(\':\').next()==Some("StopIteration")'
        code=('{'+setup+before+'let '+outcome+':'+flow+'='+call+';match '+outcome+'{Ok(value)=>Some(value),Err('+error+')=>'
              'if '+stop+'{None}else{return Err('+error+')}}}')
        return Expression(code,kind)



def _next_calls(registry):
    if not hasattr(registry,'source_next_calls'):
        registry.source_next_calls={}
        from .native_callback_effects import register
        register(registry.model,lambda plan,node:any(key[:2]==(plan.index,id(node))for key in registry.source_next_calls))
    return registry.source_next_calls


def analyze_next(registry,plan,node,value,environment):
    """builtin next() on an instance whose class defines __next__: the __next__ result cell, else None."""
    from .native_classes import shape,InstanceType
    from .native_instance_calls import slot_member
    from .native_aot_callables import analyze_values
    model=registry.model;kind=shape(value)
    if not isinstance(kind,InstanceType)or not _next_protocol(model,kind):return None
    key=plan.index,id(node),kind
    member=slot_member(model,kind,'__next__',node)
    callback=analyze_values(model.callable_cells,plan,node,member.function_cell,CallArguments((Argument(node),),()),
                            [value],[],environment,identity=('source_next_call',kind))
    _next_calls(registry)[key]=IterationSite(member,callback)
    return callback.result


def emit_next(registry,emitter,node,arguments,wanted):
    """next(instance[, default]): call __next__; with a default, StopIteration (or a subclass) selects it."""
    from .native_classes import Expression,shape
    from .native_module_linking import ClassReferenceType
    from .native_class_binding_contexts import CapturedClassContext
    from .native_aot_callables import emit_values
    from .native_class_calls import body_synchronous
    from .native_exception_values import is_stop
    site=_next_calls(registry).get((emitter.plan.index,id(node),arguments[0].kind))
    if site is None:return None
    kind=shape(site.callback.result)
    setup,instance=emitter.capture(arguments[0])
    reference,outcome,error=(emitter.fresh()for _ in range(3))
    setup+='let '+reference+'={'+instance.code+'.borrow().class_definition.clone()};'
    context=Expression(reference,ClassReferenceType(site.member.owner.index))
    before,function=emitter.capture(registry.model.class_namespaces.emit_get(emitter,node,context,site.member))
    result=emit_values(emitter,node,site.callback,function,[Expression(instance.code+'.clone()',instance.kind)],[],kind,
                       captured_class_context=CapturedClassContext(site.member,context))
    flow='ClassResult<'+emitter.rust_type(kind)+'>'
    body='Ok('+result.code+')'
    call=('(||->'+flow+'{'+body+'})()'if body_synchronous(emitter.model,emitter.plan)else'(async{'+body+'}).await')
    value=emitter.fresh()
    present=emitter.coerce(Expression(value,kind),wanted,node)
    if len(arguments)==2:
        stop=is_stop(emitter,error)if emitter.model.exceptions.used else error+'.message.split(\':\').next()==Some("StopIteration")'
        absent=emitter.coerce(arguments[1],wanted,node)
        failure='if '+stop+'{'+absent+'}else{return Err('+error+')}'
    else:failure='return Err('+error+')'
    code='{'+setup+before+'let '+outcome+':'+flow+'='+call+';match '+outcome+'{Ok('+value+')=>'+present+',Err('+error+')=>'+failure+'}}'
    return Expression(code,wanted)
