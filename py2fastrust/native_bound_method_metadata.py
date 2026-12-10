"""Project metadata from an evaluated source bound-method payload."""
NAMES = frozenset({'__name__', '__self__', '__func__'})


def analyze(bound, plan, node, receiver):
    from .native_aot_callables import function_kind
    from .native_class_descriptors import ClassMethodTarget
    from .native_classes import ClassUnsupported, shape

    if node.attr not in NAMES:
        return None
    model = bound.model
    key = plan.index, id(node)
    sites = model.__dict__.setdefault('bound_method_metadata', set())
    sites.discard(key)
    kind = shape(receiver)
    if not function_kind(kind) or not kind.methods:
        return None
    if kind.definitions or kind.builtins or kind.members:
        return None
    if node.attr == '__name__':
        result = model.cell(plan, node, 'str')
    elif node.attr == '__func__':
        if not all(isinstance(target, ClassMethodTarget) for target in kind.methods):
            raise ClassUnsupported(node, 'bound method __func__ requires the original captured class-slot function; a receiver-only payload cannot expose that function identity',
                                   proof='captured bound method function identity')
        result = model.cell(plan, node, 'function', tuple(sorted({target.definition for target in kind.methods})))
    else:
        result = model.cell(plan, node)
        for target in kind.methods:
            value = model.cell_for_kind(bound.receiver_kind(target))
            if not model.namespace.contribute(result, value, node, force=True):
                model.contribute(result, value, node)
    sites.add(key)
    return model.remember(plan, node, result)


def emit(bound, emitter, node):
    from .native import _string
    from .native_aot_callables import AotFunctionType
    from .native_callable_carriers import dispatch
    from .native_class_descriptors import ClassMethodTarget
    from .native_classes import Expression
    from .native_function_metadata import text_code

    if (emitter.plan.index, id(node)) not in getattr(bound.model, 'bound_method_metadata', ()):
        return None
    wanted = emitter.kind(node)
    before, method = emitter.capture(emitter.expression(node.value))

    def branch(target, payload):
        function = Expression(payload + '.bound.function', AotFunctionType((target.definition,)))
        if node.attr == '__self__':
            value = Expression(payload + '.bound.receiver.clone()', bound.receiver_kind(target))
        elif node.attr == '__func__':
            value = Expression(function.code + '.clone()', function.kind)
        elif isinstance(target, ClassMethodTarget):
            value = Expression(text_code(emitter, '__name__', function), 'str')
        else:
            name = bound.provider.plans[target.definition].node.name
            value = Expression('{let _=&' + payload + ';NativeText::from(' + _string(name) + ')}', 'str')
        return emitter.coerce(value, wanted, node)

    code = dispatch(emitter, method.kind, method.code, branch, borrow=True)
    return Expression('{' + before + code + '}', wanted)
