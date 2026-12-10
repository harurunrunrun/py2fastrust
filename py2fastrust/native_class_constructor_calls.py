"""Invoke captured source class references through their constructor protocol."""
from dataclasses import dataclass


@dataclass
class ConstructorSite:
    owner: object
    result: object
    error: str|None=None
    new_member: object=None
    new_call: object=None
    named_tuple: object=None


def analyze(provider,plan,node,kind,arguments,positional,keywords,environment,*,identity=None):
    from .native_classes import Cell
    from .native_aot_callables import binding_error
    from .call_semantics import CallBindingError
    from .native_types import EMPTY
    model=provider.model
    owner=next(owner for owner in model.classes.values()if owner.index==kind.definition)
    if owner.typed_dict:
        if len(positional)>1:
            return ConstructorSite(owner,Cell(EMPTY),f'TypeError: dict expected at most 1 argument, got {len(positional)}')
        result=model.mappings.analyze_builtin(plan,node,'dict',positional,keywords,environment,
                                              lambda kind:model.cell(plan,node,kind,identity=('typed_dict',owner.index,identity)))
        return ConstructorSite(owner,result)
    tuples=model.class_namespaces.named_tuples
    if owner.index in tuples.records:
        named=tuples.bind_values(plan,node,owner,arguments,positional,keywords,
                                identity=('captured_named_tuple',owner.index,identity))
        return ConstructorSite(owner,named.result,named_tuple=named)
    from .native_abc import construction_error
    abstract_error = construction_error(owner)
    if abstract_error is not None:
        if '__new__' in owner.methods:
            raise ClassUnsupported(node, 'constructing an abstract class with a custom __new__ needs the ABC allocation protocol',
                                   proof='abstract allocation inside object.__new__')
        if '__init__' not in owner.methods and (positional or keywords):
            abstract_error = f'TypeError: {owner.node.name}() takes no arguments'
        return ConstructorSite(owner, Cell(EMPTY), abstract_error)
    if '__new__' in owner.methods:
        return analyze_new(provider,plan,node,owner,kind,arguments,positional,keywords,environment,identity)
    constructor=owner.methods.get('__init__')
    failure=None
    from .native_dataclasses import record_of,analyze_construct
    if constructor is None and record_of(model,owner)is not None:
        _,failure=analyze_construct(model,plan,node,owner,arguments,positional,keywords,environment,identity)
        if failure:return ConstructorSite(owner,Cell(EMPTY),failure)
        owner.used=True
        owner.allocates=True
        result=model.cell(plan,node,'object',(model.class_key(owner),),identity=('captured_constructor',owner.index,identity))
        return ConstructorSite(owner,result)
    if constructor is not None:
        try:constructor.signature.plan(arguments,implicit_count=1,allow_variadic=True)
        except CallBindingError as error:
            from .native_vendored_guards import check_binding
            check_binding(model,constructor,node,error)
            failure=binding_error(constructor,arguments,error,implicit_count=1)
    elif positional or keywords:
        failure=f'TypeError: {owner.node.name}() takes no arguments'
    if failure:return ConstructorSite(owner,Cell(EMPTY),failure)
    owner.used=True
    owner.allocates=True
    result=model.cell(plan,node,'object',(model.class_key(owner),),identity=('captured_constructor',owner.index,identity))
    if constructor is not None:
        model.bind_captured(plan,node,constructor,[result]+positional,keywords,environment)
    return ConstructorSite(owner,result)


def analyze_new(provider, plan, node, owner, reference, arguments, positional, keywords, environment, identity):
    from .call_semantics import Argument, CallArguments
    from .native_aot_callables import analyze_values
    from .native_classes import Cell, ClassUnsupported, InstanceType, shape
    from .native_types import EMPTY, alternatives

    model = provider.model
    registry = model.class_namespaces
    member = registry.member(owner, '__new__')
    if member.descriptor == 'pending' and not model.final:
        from .native_guard_flow import AnalysisPending
        raise AnalysisPending()
    if member.descriptor != 'staticmethod':
        raise ClassUnsupported(node, 'source __new__ needs its static method descriptor',
                               proof='source __new__ descriptor binding')
    registry.observe_method(member, node)
    owner.used = True
    call = analyze_values(provider, plan, node, member.function_cell,
                          CallArguments((Argument(node),) + arguments.positional, arguments.keywords),
                          [Cell(reference), *positional], keywords, environment,
                          identity=('source_new', owner.index, identity))
    result = Cell(EMPTY) if call.errors and not call.targets else call.result
    for kind in alternatives(shape(result)):
        if not isinstance(kind, InstanceType):
            continue
        from .native_class_inheritance import mro_indices
        actual = model.classes[kind.name]
        if owner.index in mro_indices(actual):
            raise ClassUnsupported(node, 'this __new__ can return an instance of the requested class or its subclass; the returned instance must run its own __init__',
                                   proof='source __new__ result outside the requested class hierarchy')
    return ConstructorSite(owner, result, new_member=member, new_call=call)


def requires_result_check(plan):
    from .native_classes import shape
    from .native_types import EmptyType, alternatives

    return plan is not None and any(part != 'none' and not isinstance(part, EmptyType)
                                    for part in alternatives(shape(plan.result)))


def finish_initializer(emitter, plan, invocation):
    """Check the original initializer result at the constructor boundary."""
    if not requires_result_check(plan):
        return invocation + '?;'
    from .native_class_builtins import _type_name
    from .native_classes import Expression, shape
    from .native_unions import project

    value, checked = emitter.fresh(), emitter.fresh()

    def branch(kind, code):
        if kind == 'none':
            return 'Ok(())'
        type_name = _type_name(emitter, Expression(code, kind), plan.node)
        return f'Err(class_initializer_result_error({type_name},{plan.node.lineno},{emitter.location_code()}))'

    check = project(shape(plan.result), value, branch)
    # Keep the result alive until the type error has been created, then
    # discard it before propagating the error out of the constructor.
    return f'{{let {value}={invocation}?;let {checked}:ClassResult<()>={check};let _={value};{checked}}}?;'


def initializer_runtime(linked):
    location = 'ClassLocation' if linked else "&'static str"
    return """
#[cold]
fn class_initializer_result_error(name:&str,line:usize,scope:__LOCATION__)->NativeError {
    let mut end=name.len().min(200);
    while !name.is_char_boundary(end){end-=1;}
    let mut error=native_error(format!("TypeError: __init__() should return None, not '{}'", &name[..end]),line,scope);
    error.origin_visible=false;
    error
}
""".replace('__LOCATION__', location)



def analyze_invalid_direct(model,plan,node,owner,reference,arguments,positional,keywords,environment):
    """Route special constructors and invalid bindings through captured calls."""
    from .call_semantics import CallBindingError
    constructor=owner.methods.get('__init__')
    from .native_dataclasses import record_of
    if owner.typed_dict or owner.abstract_methods or '__new__' in owner.methods:
        invalid=True
    elif constructor is None and record_of(model,owner)is not None:
        # The generated __init__ binds through the captured constructor ABI.
        invalid=True
    elif constructor is None:
        invalid=bool(positional or keywords)
    else:
        try:constructor.signature.plan(arguments,implicit_count=1,allow_variadic=True)
        except CallBindingError:invalid=True
        else:invalid=False
    if not invalid:return None
    from .native_aot_callables import analyze_values
    site=analyze_values(model.callable_cells,plan,node,reference,arguments,positional,keywords,environment)
    model.callable_cells.sites[(plan.index,id(node))]=site
    model.module_linker.class_calls.pop((plan.index,id(node)),None)
    return model.remember(plan,node,site.result)


def emit(emitter,node,site,reference,positional,keywords,wanted,*,source_call_location=None,defining_context=None):
    from .native import _string
    from .native_classes import Expression,shape,ClassUnsupported,InstanceType
    from .call_semantics import CallBindingError
    owner=site.owner
    if site.named_tuple is not None:
        return emitter.model.class_namespaces.named_tuples.emit_values(
            emitter,node,site.named_tuple,reference,positional,keywords,wanted).code
    if site.error:
        return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+_string(site.error)+'.to_owned())',node)
    if owner.typed_dict:
        value=emitter.model.mappings.emit_builtin(emitter,node,'dict',positional,dict(keywords),shape(site.result))
        return emitter.coerce(value,wanted,node)
    if site.new_call is not None:
        from .native_aot_callables import emit_values

        registry=emitter.model.class_namespaces
        before, function=emitter.capture(registry.emit_get(emitter,node,reference,site.new_member))
        called=emit_values(emitter,node,site.new_call,function,[reference,*positional],keywords,wanted,
                           source_call_location=source_call_location)
        return '{'+before+called.code+'}'
    constructor=owner.methods.get('__init__')
    values=[]
    from .native_dataclasses import record_of,emit_values as dataclass_values
    if constructor is None and record_of(emitter.model,owner)is not None:values=dataclass_values(emitter,node,owner,positional,keywords)
    if constructor is not None:
        default_emitter=emitter.model.emitter(constructor)
        from .native_variadic import pack_emission,pack_keyword_emission
        try:
            bound=constructor.signature.without_receiver().bind(positional,keywords,default_emitter.captured_defaults(constructor),
                pack_positional=lambda members:pack_emission(emitter,constructor,members,node),
                pack_keyword=lambda members:pack_keyword_emission(emitter,constructor,members,node))
        except CallBindingError as error:raise ClassUnsupported(node,str(error))from None
        values=[emitter.coerce(value,shape(constructor.arguments[name]),node)for name,value in zip(bound.parameters,bound.values)]
    from .native_class_identity_demand import token as identity_token
    from .native_source_state import call_arguments
    state_values=call_arguments(emitter,node,constructor)if constructor is not None else None
    from .native_class_value_demands import marker_constructor
    prefix=([] if state_values is not None and marker_constructor(emitter.model,owner)
            else emitter.constructor_context_arguments(owner,reference.code if defining_context is None else defining_context))
    identity_setup=''
    if identity_token(emitter.model,owner):
        identity=emitter.fresh()
        identity_setup=f'let {identity}='+emitter.at('class_value_next_id()',source_call_location or node)+';'
        prefix.append(identity)
    values=prefix+values
    name='class_construct_'+str(owner.index)
    if state_values is not None:
        name='class_state_construct_'+str(owner.index)
        values.extend(state_values)
    from .native_scalar_data_results import constructor_name
    name=constructor_name(emitter,node,owner,name)
    invocation=name+'(class_scope.clone()'+(','+','.join(values)if values else'')+')'
    from .native_class_calls import call
    invocation=call(emitter,invocation,constructor,source_call_location or node)
    from .native_class_inheritance import method_module
    module=method_module(owner,constructor,reference.code)
    context=(''if defining_context is not None else
             emitter.prepare_call_context(constructor,None,owner,module+'.clone()',node=node))
    body=('{'+identity_setup+context+invocation+'}')if identity_setup or context else invocation
    return emitter.coerce(Expression(body,InstanceType(emitter.model.class_key(owner))),wanted,node)
