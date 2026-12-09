"""Retained deque methods keep the same queue as immediate member calls."""

from dataclasses import dataclass

from .native_types import EMPTY, alternatives

APPEND = frozenset({'append', 'appendleft'})
POP = frozenset({'pop', 'popleft'})
NAMES = APPEND | POP | {'rotate'}


@dataclass(frozen=True)
class DequeMethod:
    name: str
    receiver: object
    _native_bound_deque_method = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_python_type_name = 'builtin_function_or_method'

    @property
    def _native_kind_tag(self):
        return 'deque_method_' + self.name + '_' + str(self.receiver.index)

    @property
    def _native_owned_kinds(self):
        return (self.receiver,)


def acquire(model, plan, node, kinds):
    result = model.cell(plan, node)
    for kind in kinds:
        model.namespace.contribute(result, model.cell_for_kind(DequeMethod(node.attr, kind)), node, force=True)
    return result


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project

    if node.attr not in NAMES or not all(isinstance(kind, DequeMethod) for kind in alternatives(wanted)):
        return None
    setup, owner = emitter.capture(emitter.expression(node.value))

    def retain(kind, code):
        method = DequeMethod(node.attr, kind)
        return emitter.coerce(Expression('(' + code + ').clone()', method), wanted, node)

    return Expression('{' + setup + project(owner.kind, owner.code, retain) + '}', wanted)


def _binding_error(name, count, keywords):
    if keywords:
        return f'TypeError: deque.{name}() takes no keyword arguments'
    if name in APPEND and count != 1:
        return f'TypeError: deque.{name}() takes exactly one argument ({count} given)'
    if name in POP and count:
        return f'TypeError: deque.{name}() takes no arguments ({count} given)'
    if name == 'rotate' and count > 1:
        return f'TypeError: rotate expected at most 1 argument, got {count}'
    return None


def analyze_call(model, plan, node, method, arguments, keywords):
    name = method.name
    identity = ('bound_deque', method)
    if _binding_error(name, len(arguments), keywords) is not None:
        return model.cell(plan, node, EMPTY, identity=identity)
    if name in APPEND:
        model.deques._contribute(method.receiver.record.element, arguments[0], node)
    elif name in POP:
        result = model.cell(plan, node, identity=identity)
        model.deques._contribute(result, method.receiver.record.element, node)
        return result
    elif arguments:
        model.deques.indexes._index(node, arguments[0])
    return model.cell(plan, node, 'none', identity=identity)


def emit_call(emitter, node, method, callee, arguments, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression

    error = _binding_error(method.name, len(arguments), keywords)
    if error is not None:
        return _error(emitter, node, wanted, _string(error) + '.to_owned()')
    owner = Expression('(' + callee + ')', method.receiver)
    value = emitter.model.deques.emit_end_operation(emitter, node, owner, method.name, arguments)
    result = emitter.fresh()
    return Expression(f'{{let {result}=' + emitter.coerce(value, wanted, node) + f';{result}}}', wanted)
