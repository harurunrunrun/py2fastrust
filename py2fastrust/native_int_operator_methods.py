"""Binary special methods of integers: bound ``bit.__and__`` and the ``int.__add__`` slot wrapper.

The method-wrapper keeps its receiver, so the stored value is the receiver
itself (the same representation as a saved int bit method). A call with one
integer argument is the corresponding binary operator, with the operands
swapped for reflected methods, so it shares the operator's exact arithmetic,
widening and error behavior. Other arguments would return NotImplemented and
are not implemented here. The unbound slot wrapper read from ``int`` or
``bool`` (receiver None) takes the receiver as its first argument.
"""
import ast
from dataclasses import dataclass

from .native_types import EMPTY, alternatives


_OPERATORS = {'add': ast.Add, 'sub': ast.Sub, 'mul': ast.Mult, 'floordiv': ast.FloorDiv,
              'truediv': ast.Div, 'mod': ast.Mod, 'lshift': ast.LShift, 'rshift': ast.RShift,
              'and': ast.BitAnd, 'or': ast.BitOr, 'xor': ast.BitXor}
NAMES = frozenset(f'__{prefix}{name}__' for name in _OPERATORS for prefix in ('', 'r'))
RECEIVERS = frozenset({'int', 'bool', 'int_bool'})
_ARGUMENTS = frozenset({'int', 'bool', 'int_bool'})


@dataclass(frozen=True)
class OperatorMethod:
    name: str
    receiver: object
    _native_int_bit_method = True
    _native_int_operator_method = True
    _native_stored_reference = True
    _native_reference_cloneable = True

    @property
    def _native_python_type_name(self):
        return 'wrapper_descriptor' if self.receiver is None else 'method-wrapper'

    @property
    def _native_kind_tag(self):
        from .native_types import kind_tag
        return 'int_operator_method_' + self.name.strip('_') + '_' + ('descriptor' if self.receiver is None else kind_tag(self.receiver))

    @property
    def operator(self):
        name = self.name.strip('_')
        reflected = name.startswith('r') and name[1:] in _OPERATORS
        return _OPERATORS[name[1:] if reflected else name](), reflected


def is_method(kind):return isinstance(kind, OperatorMethod)


def _integer_class(kind):
    from .native_aot_callables import function_kind
    from .native_type_objects import BuiltinClass, legacy_class
    if function_kind(kind) and len(kind.targets) == 1:
        kind = legacy_class(kind.targets[0])
    return isinstance(kind, BuiltinClass) and kind.name in {'int', 'bool'}


def captures_call(kind, name):
    kinds = alternatives(kind)
    if name not in NAMES or not kinds:return False
    return all(part in RECEIVERS for part in kinds) or len(kinds) == 1 and _integer_class(kinds[0])


def acquire(model, plan, node, receiver):
    from .native_classes import shape
    if not isinstance(node, ast.Attribute) or not captures_call(shape(receiver), node.attr):return None
    result = model.cell(plan, node)
    for kind in alternatives(shape(receiver)):
        method = OperatorMethod(node.attr, None if _integer_class(kind) else kind)
        model.namespace.contribute(result, model.cell_for_kind(method), node, force=True)
    sites = model.__dict__.setdefault('int_operator_method_attributes', set())
    sites.add((plan.index, id(node)))
    return result


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project
    if (emitter.plan.index, id(node)) not in getattr(emitter.model, 'int_operator_method_attributes', ()):return None
    before, receiver = emitter.capture(emitter.expression(node.value))

    def retain(kind, code):
        if _integer_class(kind):
            return emitter.coerce(Expression('{let _=&(' + code + ');()}', OperatorMethod(node.attr, None)), wanted, node)
        return emitter.coerce(Expression('(' + code + ').clone()', OperatorMethod(node.attr, kind)), wanted, node)

    return Expression('{' + before + project(receiver.kind, receiver.code, retain) + '}', wanted)


def binding_error(method, count, keywords):
    if keywords:return f'TypeError: wrapper {method.name}() takes no keyword arguments'
    if method.receiver is None:
        if count == 0:return f"TypeError: descriptor '{method.name}' of 'int' object needs an argument"
        count -= 1
    if count != 1:return f'TypeError: expected 1 argument, got {count}'
    return None


def analyze_call(model, plan, node, method, positional, keywords):
    from .native_classes import ClassUnsupported, shape
    identity = ('int_operator_method_call', method)
    if binding_error(method, len(positional), keywords) is not None:
        model.exceptions.require(node)
        return model.cell(plan, node, EMPTY, identity=identity)
    if method.receiver is None:
        kinds = alternatives(shape(positional[0]))
        if kinds == (None,) and not model.final:return model.cell(plan, node, identity=identity)
        if not all(kind in _ARGUMENTS for kind in kinds):
            raise ClassUnsupported(node, f'int.{method.name} applied to a non-int object needs the descriptor TypeError path; int receivers are implemented',
                                   types=(('receiver', shape(positional[0])),), proof='int slot wrapper receiver check')
        receiver, positional = positional[0], positional[1:]
    else:
        receiver = model.cell_for_kind(method.receiver)
    kinds = alternatives(shape(positional[0]))
    if kinds == (None,) and not model.final:return model.cell(plan, node, identity=identity)
    if not all(kind in _ARGUMENTS for kind in kinds):
        raise ClassUnsupported(node, f'int.{method.name} with a non-integer argument returns NotImplemented; integer arguments are implemented',
                               types=(('argument', shape(positional[0])),), proof='int method-wrapper NotImplemented result')
    operator, reflected = method.operator
    left, right = (positional[0], receiver) if reflected else (receiver, positional[0])
    return model.binary(plan, node, operator, left, right, identity=identity)


def emit_call(emitter, node, method, callee, positional, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression
    failure = binding_error(method, len(positional), keywords)
    if failure is not None:return _error(emitter, node, wanted, _string(failure) + '.to_owned()').code
    operator, reflected = method.operator
    if method.receiver is None:
        receiver, positional = positional[0], positional[1:]
    else:
        receiver = Expression('(' + callee + ').clone()', method.receiver)
    left, right = (positional[0], receiver) if reflected else (receiver, positional[0])
    return emitter.binary(operator, left, right, node, wanted, identity=('int_operator_method_call', method)).code


def compare(operator, left, right, node):
    from .native_classes import ClassUnsupported
    if not (is_method(left.kind) or is_method(right.kind)):return None
    if not isinstance(operator, (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)):return None
    a, b = left.kind, right.kind
    if is_method(a) and is_method(b) and a.receiver is None and b.receiver is None or (is_method(a) and a.receiver is None) != (is_method(b) and b.receiver is None):
        # Slot wrappers are unique per type and name; they never equal a bound method or another value.
        equal = is_method(a) and is_method(b) and a.name == b.name and a.receiver is None and b.receiver is None
        return str(not equal if isinstance(operator, (ast.IsNot, ast.NotEq)) else equal).lower()
    raise ClassUnsupported(node, 'comparing a bound int method needs the method-wrapper and receiver object identities',
                           proof='builtin bound method identity')
