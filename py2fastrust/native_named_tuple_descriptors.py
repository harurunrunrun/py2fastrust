"""Typed field descriptors created by canonical NamedTuple classes."""

import ast
from dataclasses import dataclass

from .native_types import EMPTY, TupleSequenceType, TupleType, alternatives, tuple_field


@dataclass(frozen=True)
class FieldDescriptor:
    owner: int
    index: int
    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_python_type_name = '_tuplegetter'

    @property
    def _native_kind_tag(self):
        return f'named_tuple_descriptor_{self.owner}_{self.index}'

    @property
    def doc(self):
        return f'Alias for field number {self.index}'


def acquire(registry, plan, node, receiver):
    from .native_classes import Cell, shape
    from .native_module_linking import ClassReferenceType

    kind = shape(receiver)
    if isinstance(kind, FieldDescriptor) and node.attr == '__doc__':
        registry.attributes[(plan.index, id(node))] = ('descriptor_doc', None, kind)
        return registry.model.cell(plan, node, 'str')
    if not isinstance(kind, ClassReferenceType):
        return None
    record = registry.records.get(kind.definition)
    if record is None or node.attr not in record.names:
        return None
    descriptor = FieldDescriptor(kind.definition, record.names.index(node.attr))
    registry.attributes[(plan.index, id(node))] = ('descriptor', record, descriptor)
    return registry.model.remember(plan, node, Cell(descriptor))


def binding_error(positional, keywords):
    if keywords:
        return 'TypeError: wrapper __get__() takes no keyword arguments'
    if not positional:
        return 'TypeError: __get__ expected at least 1 argument, got 0'
    if len(positional) > 2:
        return f'TypeError: __get__ expected at most 2 arguments, got {len(positional)}'
    return None


def analyze_call(model, plan, node, environment):
    from .native_classes import shape, tuple_cell

    callee = node.func
    if not isinstance(callee, ast.Attribute) or callee.attr != '__get__':
        return None
    sites = model.__dict__.setdefault('named_tuple_get_calls', {})
    key = plan.index, id(node)
    sites.pop(key, None)
    descriptor = shape(model.expression(plan, callee.value, environment))
    if not isinstance(descriptor, FieldDescriptor):
        return None
    from .call_semantics import normalize_call, CallBindingError
    from .native_classes import ClassUnsupported

    try:
        invocation = normalize_call(node)
    except CallBindingError as error:
        raise ClassUnsupported(node, str(error), proof='NamedTuple field descriptor argument binding') from None
    positional = [model.expression(plan, argument.expression, environment) for argument in invocation.positional]
    for keyword in invocation.keywords:
        model.expression(plan, keyword.expression, environment)
    error = binding_error(invocation.positional, invocation.keywords)
    sites[key] = descriptor, error
    identity = ('named_tuple_descriptor_get', descriptor)
    if error:
        model.exceptions.require(node)
        return model.remember(plan, node, model.cell(plan, node, EMPTY, identity=identity))
    receiver = positional[0]
    if tuple_cell(receiver) and descriptor.index < len(receiver.root().args):
        return model.remember(plan, node, receiver.root().args[descriptor.index])
    kind = shape(receiver)
    if kind is None:
        return model.remember(plan, node, model.cell(plan, node, identity=identity))
    model.exceptions.require(node)
    result = model.cell(plan, node, EMPTY, identity=identity)
    owner = shape(positional[1]) if len(positional) == 2 else 'none'
    for choice in alternatives(kind):
        if isinstance(choice, TupleType) and descriptor.index < len(choice.fields):
            model.contribute(result, model.cell_for_kind(choice.fields[descriptor.index]), node)
        elif isinstance(choice, TupleSequenceType):
            model.contribute(result, model.cell_for_kind(choice.element), node)
        elif choice == 'none' and any(part is not None and part != 'none' for part in alternatives(owner)):
            model.contribute(result, model.cell_for_kind(descriptor), node)
    return model.remember(plan, node, result)


def emit_call(emitter, node):
    from .call_semantics import normalize_call
    from .native import _string
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_unions import project

    site = getattr(emitter.model, 'named_tuple_get_calls', {}).get((emitter.plan.index, id(node)))
    if site is None:
        return None
    descriptor, binding = site
    setup = 'let _=' + emitter.expression(node.func.value).code + ';'
    invocation = normalize_call(node)
    values = {}
    for argument in invocation.evaluation_order:
        before, value = emitter.capture(emitter.expression(argument.expression))
        setup += before
        values[id(argument.expression)] = value
    wanted = emitter.kind(node)

    def fail(message):
        return emitter.at(f'Err::<{emitter.rust_type(wanted)},String>({message})', node)

    def error(message):
        return fail(_string(message) + '.to_owned()')

    if binding:
        return Expression('{' + setup + error(binding) + '}', wanted)
    receiver = values[id(invocation.positional[0].expression)]
    owner = values[id(invocation.positional[1].expression)] if len(invocation.positional) == 2 else Expression('()', 'none')
    index = descriptor.index

    def select(kind, code):
        if kind == 'none':
            def class_access(owner_kind, _):
                if owner_kind == 'none':
                    return error('TypeError: __get__(None, None) is invalid')
                return emitter.coerce(Expression('()', descriptor), wanted, node)
            return project(owner.kind, owner.code, class_access)
        if isinstance(kind, TupleType):
            if index >= len(kind.fields):
                return error('IndexError: tuple index out of range')
            return emitter.coerce(Expression(tuple_field(code, index) + '.clone()', kind.fields[index]), wanted, node)
        if isinstance(kind, TupleSequenceType):
            item = emitter.at(f'({code}).as_slice().get({index}).cloned().ok_or_else(||"IndexError: tuple index out of range".to_owned())', node)
            return emitter.coerce(Expression(item, kind.element), wanted, node)
        type_name = _type_name(emitter, Expression(code, kind), node)
        message = _string(f"TypeError: descriptor for index '{index}' for tuple subclasses doesn't apply to '{{}}' object")
        return fail(f'format!({message},{type_name})')

    return Expression('{' + setup + project(receiver.kind, receiver.code, select) + '}', wanted)
