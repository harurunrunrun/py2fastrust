"""Bound binary special methods of integers, such as ``bit.__and__``.

The method-wrapper keeps its receiver, so the stored value is the receiver
itself (the same representation as a saved int bit method). A call with one
integer argument is the corresponding binary operator, with the operands
swapped for reflected methods, so it shares the operator's exact arithmetic,
widening and error behavior. Other arguments would return NotImplemented and
are not implemented here.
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
    _native_python_type_name = 'method-wrapper'

    @property
    def _native_kind_tag(self):
        from .native_types import kind_tag
        return 'int_operator_method_' + self.name.strip('_') + '_' + kind_tag(self.receiver)

    @property
    def operator(self):
        name = self.name.strip('_')
        reflected = name.startswith('r') and name[1:] in _OPERATORS
        return _OPERATORS[name[1:] if reflected else name](), reflected


def is_method(kind):return isinstance(kind, OperatorMethod)


def captures_call(kind, name):
    kinds = alternatives(kind)
    return name in NAMES and bool(kinds) and all(part in RECEIVERS for part in kinds)


def acquire(model, plan, node, receiver):
    from .native_classes import shape
    if not isinstance(node, ast.Attribute) or not captures_call(shape(receiver), node.attr):return None
    result = model.cell(plan, node)
    for kind in alternatives(shape(receiver)):
        model.namespace.contribute(result, model.cell_for_kind(OperatorMethod(node.attr, kind)), node, force=True)
    sites = model.__dict__.setdefault('int_operator_method_attributes', set())
    sites.add((plan.index, id(node)))
    return result


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project
    if (emitter.plan.index, id(node)) not in getattr(emitter.model, 'int_operator_method_attributes', ()):return None
    before, receiver = emitter.capture(emitter.expression(node.value))

    def retain(kind, code):
        return emitter.coerce(Expression('(' + code + ').clone()', OperatorMethod(node.attr, kind)), wanted, node)

    return Expression('{' + before + project(receiver.kind, receiver.code, retain) + '}', wanted)


def binding_error(method, count, keywords):
    if keywords:return f'TypeError: wrapper {method.name}() takes no keyword arguments'
    if count != 1:return f'TypeError: expected 1 argument, got {count}'
    return None


def analyze_call(model, plan, node, method, positional, keywords):
    from .native_classes import ClassUnsupported, shape
    identity = ('int_operator_method_call', method)
    if binding_error(method, len(positional), keywords) is not None:
        model.exceptions.require(node)
        return model.cell(plan, node, EMPTY, identity=identity)
    kinds = alternatives(shape(positional[0]))
    if kinds == (None,) and not model.final:return model.cell(plan, node, identity=identity)
    if not all(kind in _ARGUMENTS for kind in kinds):
        raise ClassUnsupported(node, f'int.{method.name} with a non-integer argument returns NotImplemented; integer arguments are implemented',
                               types=(('argument', shape(positional[0])),), proof='int method-wrapper NotImplemented result')
    operator, reflected = method.operator
    receiver = model.cell_for_kind(method.receiver)
    left, right = (positional[0], receiver) if reflected else (receiver, positional[0])
    return model.binary(plan, node, operator, left, right, identity=identity)


def emit_call(emitter, node, method, callee, positional, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression
    failure = binding_error(method, len(positional), keywords)
    if failure is not None:return _error(emitter, node, wanted, _string(failure) + '.to_owned()').code
    operator, reflected = method.operator
    receiver = Expression('(' + callee + ').clone()', method.receiver)
    left, right = (positional[0], receiver) if reflected else (receiver, positional[0])
    return emitter.binary(operator, left, right, node, wanted, identity=('int_operator_method_call', method)).code


def compare(operator, left, right, node):
    from .native_classes import ClassUnsupported
    if not (is_method(left.kind) or is_method(right.kind)):return None
    if not isinstance(operator, (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)):return None
    raise ClassUnsupported(node, 'comparing a bound int method needs the method-wrapper and receiver object identities',
                           proof='builtin bound method identity')
