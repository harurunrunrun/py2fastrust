"""Bound methods of a ``random.Random`` instance read as values.

``rand = rng.random`` keeps the same generator object: the method value is
the generator handle itself, and calling it advances that generator's state
exactly as ``rng.random()`` does. Its type names the method, so each call
dispatches statically to the native method adapter.
"""
import ast
from dataclasses import dataclass

from .native_types import alternatives


@dataclass(frozen=True)
class RandomMethod:
    name: str
    _native_random_method = True
    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_owned_kinds = ()
    rust = 'ClassRandomStream'

    @property
    def _native_kind_tag(self):return 'random_method_' + self.name

    @property
    def _native_python_type_name(self):
        from .native_random import C_FUNCTIONS
        return 'builtin_function_or_method' if self.name in C_FUNCTIONS else 'method'


def is_method(kind):return isinstance(kind, RandomMethod)


def acquire(model, plan, node, receiver):
    from .native_classes import shape, ClassUnsupported
    from .native_random import RandomType, METHODS
    if not isinstance(node, ast.Attribute):return None
    kinds = alternatives(shape(receiver))
    if not kinds or not any(isinstance(kind, RandomType) for kind in kinds):return None
    if not all(isinstance(kind, RandomType) for kind in kinds):
        raise ClassUnsupported(node, 'reading a method from a random.Random instance or another value needs per-branch attribute lookup; that layout is not implemented', proof='finite random instance receiver')
    if node.attr not in METHODS:
        raise ClassUnsupported(node, 'Random.' + node.attr + ' is not implemented by the native MT adapter', proof='native random method ' + node.attr)
    return model.remember(plan, node, model.cell_for_kind(RandomMethod(node.attr)))


def read(emitter, node, wanted):
    from .native_classes import Expression
    if not isinstance(node, ast.Attribute):return None
    choices = alternatives(wanted)
    if not choices or not all(is_method(kind) for kind in choices):return None
    from .native_random import RandomType
    receiver_kinds = alternatives(emitter.kind(node.value))
    if not receiver_kinds or not all(isinstance(kind, RandomType) for kind in receiver_kinds):return None
    setup, receiver = emitter.capture(emitter.expression(node.value))
    value = Expression('(' + receiver.code + ').clone()', RandomMethod(node.attr))
    return Expression('{' + setup + emitter.coerce(value, wanted, node) + '}', wanted)


def analyze_call(model, plan, node, kind, arguments, positional, keywords):
    from .native_random import binding, analyze_values, RandomCall, arguments as bound_arguments
    from .native_types import EMPTY
    factory = lambda value:model.cell_for_kind(value)
    keywords = dict(keywords)
    failure = binding(kind.name, list(positional), keywords, arguments)
    if failure:return RandomCall(factory(EMPTY), failure)
    return analyze_values(model, node, kind.name, bound_arguments(kind.name, list(positional), keywords), factory, plan=plan)


def emit_call(emitter, node, kind, record, callee, positional, keywords, wanted):
    from .native_classes import Expression
    from .native_random import emit_values, arguments as bound_arguments
    stream = emitter.fresh()
    values = None if record.error else bound_arguments(kind.name, list(positional), dict(keywords), emitter=emitter)
    result = emit_values(emitter, node, kind.name, record, values, '&' + stream)
    value = emitter.fresh()
    code = '{let ' + stream + '=(' + callee + ').clone();let ' + value + '=' + result.code + ';' + value + '}'
    return Expression(emitter.coerce(Expression(code, result.kind), wanted, node), wanted)


def comparison(emitter, operator, left, right, node):
    if not (is_method(left.kind) or is_method(right.kind)):return None
    from .native_classes import ClassUnsupported
    raise ClassUnsupported(node, 'comparing a bound random.Random method needs its method identity adapter', proof='bound random method identity')
