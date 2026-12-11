"""Call a field's exact unbound-context function without cloning its payload."""
import ast


def capture(emitter, node, site):
    from .native import _string
    from .native_aot_callables import AotFunctionType
    from .native_call_context_effects import incoming_module, unused_parent
    from .native_class_calls import synchronous
    from .native_classes import InstanceType, shape
    from .native_constant_field_projection import selected as projected
    from .native_function_instances import instanced
    from .native_global_callable_payload import metadata_observed
    from .native_initialized_owned_fields import selected as initialized

    attribute = node.func
    if not isinstance(attribute, ast.Attribute) or getattr(emitter, 'iterator_callback_context', None) is not None:
        return None
    model, plan = emitter.model, emitter.plan
    field_type = model.records.get((plan.index, id(attribute)))
    receiver_type = model.records.get((plan.index, id(attribute.value)))
    if field_type is None or receiver_type is None:
        return None
    kind, receiver_kind = shape(field_type), shape(receiver_type)
    if (not isinstance(receiver_kind, InstanceType) or not isinstance(kind, AotFunctionType)
            or len(kind.targets) != 1 or type(kind.targets[0]) is not int):
        return None
    definition = kind.targets[0]
    target = model.callable_cells.plans.get(definition)
    if (target is None or definition in site.errors or not isinstance(target.node, ast.FunctionDef)
            or target.defaults or target.node.decorator_list or instanced(model.lexical, target)
            or incoming_module(model, target) or not unused_parent(model, target)
            or not synchronous(model, target) or definition in metadata_observed(model)):
        return None
    owner = model.classes[receiver_kind.name]
    name = model.resolved_name(plan, attribute)
    if (owner.node.bases or getattr(owner, 'subclassed', False)
            or owner.node.decorator_list or owner.node.keywords or name not in owner.fields
            or any(method in owner.methods for method in ('__getattribute__', '__getattr__'))
            or shape(owner.fields[name].cell) != kind
            or getattr(model, 'class_namespaces', None) is not None
            and model.class_namespaces.lookup(owner, name) is not None):
        return None
    index = list(owner.fields).index(name)
    if projected(model, owner, index):
        return None
    before, receiver = emitter.capture(emitter.expression(attribute.value))
    if initialized(model, owner, index):
        return before + f'let _=&({receiver.code});', definition
    message = _string(f"AttributeError: '{owner.node.name}' object has no attribute '{owner.fields[name].name}'")
    checked = emitter.at(f'({receiver.code}).borrow().field_{index}.as_ref().map(|_|()).ok_or_else(||{message}.to_owned())', attribute)
    return before + checked + ';', definition
