"""Retained bound __next__ calls use the cursor behind builtin next()."""

from dataclasses import dataclass

from .native_class_iterators import iterator_kind
from .native_types import alternatives
from .references import BuiltinIdentity


@dataclass(frozen=True)
class IteratorNext:
    receiver: object
    _native_iterator_next = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_python_type_name = 'method-wrapper'

    @property
    def _native_kind_tag(self):
        return 'bound_next_' + str(self.receiver.index)

    @property
    def _native_owned_kinds(self):
        return (self.receiver,)


def supports(receiver, name):
    return name == '__next__' and all(iterator_kind(kind) for kind in alternatives(receiver))


def acquire(model, plan, node, receiver):
    from .native_classes import shape

    kinds = shape(receiver)
    if not supports(kinds, node.attr):
        return None
    result = model.cell(plan, node)
    for kind in alternatives(kinds):
        model.namespace.contribute(result, model.cell_for_kind(IteratorNext(kind)), node, force=True)
    return result


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project

    if node.attr != '__next__' or not all(isinstance(kind, IteratorNext) for kind in alternatives(wanted)):
        return None
    setup, owner = emitter.capture(emitter.expression(node.value))

    def retain(kind, code):
        return emitter.coerce(Expression('(' + code + ').clone()', IteratorNext(kind)), wanted, node)

    return Expression('{' + setup + project(owner.kind, owner.code, retain) + '}', wanted)


def _binding_error(arguments, keywords):
    if keywords:
        return 'TypeError: wrapper __next__() takes no keyword arguments'
    if arguments:
        return f'TypeError: expected 0 arguments, got {len(arguments)}'
    return None


def analyze_call(model, plan, node, method, arguments, keywords, environment):
    from .native_class_builtins import analyze
    from .native_types import EMPTY

    def result(tag=None, args=()):
        return model.cell(plan, node, tag, args, identity=('bound_next', method))

    if _binding_error(arguments, keywords) is not None:
        return result(EMPTY)
    value = model.cell_for_kind(method.receiver)
    return analyze(model, plan, node, BuiltinIdentity('next'), [value], [], environment, factory=result)


def emit_call(emitter, node, method, callee, arguments, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error, emit
    from .native_classes import Expression

    error = _binding_error(arguments, keywords)
    if error is not None:
        return _error(emitter, node, wanted, _string(error) + '.to_owned()')
    return emit(emitter, node, BuiltinIdentity('next'), [Expression(callee, method.receiver)], {}, wanted, wanted)
