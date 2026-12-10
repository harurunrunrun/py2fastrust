"""Original descriptor __set_name__ calls on a class namespace snapshot."""
from dataclasses import dataclass

from .call_semantics import Argument, CallArguments


@dataclass
class Publication:
    caller: object
    node: object
    fields: dict


def analyze(model, caller, node, owner, environment):
    from .native_aot_callables import analyze_values
    from .native_classes import Cell, Environment, shape
    from .native_instance_calls import defines_slot
    from .native_module_linking import ClassReferenceType
    from .native_properties import PropertyType
    from .native_source_lengths import member as source_member
    from .native_types import alternatives

    namespace = model.class_namespaces
    fields = {}
    has_source = False
    for name in sorted(namespace.own_names[owner.index]):
        field = namespace.lookup(owner, name)
        if field is None or field.owner is not owner:continue
        incoming = model.namespace.incoming.get(field.key, {})
        kinds = dict.fromkeys(kind for key, value in incoming.items()
                              if key[0] in {'store', 'property_definition'} for kind in alternatives(shape(value)))
        callbacks = {}
        for kind in kinds:
            if isinstance(kind, PropertyType):
                callbacks[kind] = None
                continue
            if not defines_slot(model, kind, '__set_name__'):continue
            selected = source_member(model, kind, ('__set_name__',), node)
            if selected is None:continue
            namespace.observe_method(selected, node)
            arguments = CallArguments((Argument(node), Argument(node), Argument(node)), ())
            values = [model.cell_for_kind(kind), model.cell_for_kind(ClassReferenceType(owner.index)), Cell('str')]
            inside = Environment(environment)
            call = analyze_values(model.callable_cells, caller, node, namespace.field(selected, node), arguments, values, [], inside,
                                  identity=('source_set_name', owner.index, name, kind))
            model.replace_environment(environment, model.join(environment, inside, node, 'source_set_name'))
            callbacks[kind] = (selected, call)
            has_source = True
        if callbacks:fields[name] = callbacks
    if not has_source:return
    if not hasattr(model, 'source_set_name_sites'):
        model.source_set_name_sites = {}
        from .native_callback_effects import register
        register(model, lambda plan, source:any(site.caller is plan and site.node is source
                                               for site in model.source_set_name_sites.values()))
    model.source_set_name_sites[owner.index] = Publication(caller, node, fields)
    model.exceptions.require(node)


def _order(index):return f'set_name_order_{index}'


def layout(model):
    orders = [_order(index) for index in sorted(getattr(model, 'source_set_name_sites', {}))]
    return ''.join(f'{order}:Vec<usize>,' for order in orders), ''.join(f'{order}:Vec::new(),' for order in orders)


def _tracked(emitter, member):
    if member is None or emitter.plan.class_body is not member.owner:return False
    site = getattr(emitter.model, 'source_set_name_sites', {}).get(member.owner.index)
    return site is not None and member.name in site.fields


def _append(module, member, index):
    order = f'{module}.{_order(member.owner.index)}'
    absent = f'!{order}.contains(&{index})' if member.plan is not None else f'{module}.value_{index}.is_none()'
    return f'if {absent}{{{order}.push({index});}}'


def store(emitter, member, module, index, value):
    if not _tracked(emitter, member):return f'{module}.borrow_mut().value_{index}=Some({value});'
    saved, fields = emitter.fresh(), emitter.fresh()
    return (f'{{let {saved}={value};let mut {fields}={module}.borrow_mut();'
            + _append(fields, member, index) + f'{fields}.value_{index}=Some({saved});}}')


def note_definition(emitter, member):
    if not _tracked(emitter, member):return ''
    fields = emitter.fresh()
    index = emitter.model.namespace.index(member.key)
    return f'{{let mut {fields}=class_scope.globals.borrow_mut();' + _append(fields, member, index) + '}'


def take(emitter, member, module, index):
    if not _tracked(emitter, member):return f'{{{module}.borrow_mut().value_{index}.take()}}'
    fields = emitter.fresh()
    return (f'{{let mut {fields}={module}.borrow_mut();'
            f'{fields}.{_order(member.owner.index)}.retain(|&position|position!={index});{fields}.value_{index}.take()}}')


def _call(emitter, node, name, owner, reference, value, selected, call):
    from .native import _string
    from .native_aot_callables import emit_values
    from .native_class_binding_contexts import CapturedClassContext
    from .native_class_calls import entry_result
    from .native_classes import Expression, shape
    from .native_module_linking import ClassReferenceType

    before, value = emitter.capture(Expression(f'({value.code}).clone()', value.kind))
    descriptor = emitter.fresh()
    before += f'let {descriptor}={{({value.code}).borrow().class_definition.clone()}};'
    context = Expression(descriptor, ClassReferenceType(selected.owner.index))
    namespace = emitter.model.class_namespaces
    setup, function = emitter.capture(namespace.emit_get(emitter, node, context, selected))
    class_value = Expression(reference + '.clone()', ClassReferenceType(owner.index))
    label = Expression('NativeText::from(' + _string(name) + ')', 'str')
    invocation = emit_values(emitter, node, call, function, [value, class_value, label], [], shape(call.result),
                             captured_class_context=CapturedClassContext(selected, context))
    code = 'Ok::<(),NativeError>({let _=' + invocation.code + ';})'
    captured = '(||{' + code + '})()' if entry_result(emitter.model, emitter.plan) else '(async{' + code + '}).await'
    descriptor_name = emitter.model.classes[value.kind.name].node.name
    note = _string(f'Error calling __set_name__ on {descriptor_name!r} instance {name!r} in {owner.node.name!r}')
    return ('{' + before + setup + f'if let Err(mut error)={captured}{{'
            f'error.notes.push({note}.to_owned());class_exception_sync(&error);return Err(error);}}}}')


def emit(emitter, node, owner, reference):
    from .native import _string
    from .native_classes import Expression, shape
    from .native_unions import project

    site = getattr(emitter.model, 'source_set_name_sites', {}).get(owner.index)
    if site is None:return None
    namespace = emitter.model.class_namespaces
    slots = emitter.model.namespace
    fields, order, position = (emitter.fresh() for _ in range(3))
    names, snapshot, arms = [order], [f'std::mem::take(&mut {fields}.{_order(owner.index)})'], []
    for name, callbacks in site.fields.items():
        member = namespace.lookup(owner, name)
        index, saved, value = slots.index(member.key), emitter.fresh(), emitter.fresh()
        names.append(saved)
        snapshot.append(f'{fields}.value_{index}.clone()')

        def branch(kind, code):
            if kind not in callbacks:return '()'
            hook = callbacks[kind]
            if hook is None:return f'{{*({code}).name.borrow_mut()=Some({_string(name)}.to_owned());}}'
            return _call(emitter, node, name, owner, reference, Expression(code, kind), *hook)

        body = project(shape(slots.cells[member.key]), f'(*{value})', branch)
        arms.append(f'{index}=>{{if let Some({value})={saved}.as_ref(){{{body};}}}}')
    return (f'let ({",".join(names)})={{let mut {fields}=class_scope.globals.borrow_mut();({",".join(snapshot)})}};'
            f'for {position} in {order}{{match {position}{{' + ','.join(arms) + ',_=>unreachable!()}}')
