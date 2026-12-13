"""Typed saved int bit methods and their canonical builtin descriptors."""
import ast
from dataclasses import dataclass

from .native_types import EMPTY, alternatives


NAMES = frozenset({'bit_count', 'bit_length'})
INTEGERS = frozenset({'int', 'bool', 'int_bool', 'wide'})


@dataclass(frozen=True)
class BitMethod:
    name: str
    receiver: object = None
    _native_int_bit_method = True
    _native_stored_reference = True
    _native_reference_cloneable = True

    @property
    def _native_kind_tag(self):
        from .native_types import kind_tag
        return 'int_bit_method_' + self.name + '_' + ('descriptor' if self.receiver is None else kind_tag(self.receiver))

    @property
    def _native_python_type_name(self):
        return 'method_descriptor' if self.receiver is None else 'builtin_function_or_method'


def _method(kind, name):
    from .native_aot_callables import function_kind
    from .native_type_objects import BuiltinClass, legacy_class

    if kind in INTEGERS:
        return BitMethod(name, kind)
    if function_kind(kind) and len(kind.targets) == 1:
        kind = legacy_class(kind.targets[0])
    if isinstance(kind, BuiltinClass) and kind.name in {'int', 'bool'}:
        return BitMethod(name)
    return None


def captures_call(kind, name):
    if name not in NAMES:
        return False
    kinds = alternatives(kind)
    methods = [_method(part, name) for part in kinds]
    return all(method is not None for method in methods) and (len(kinds) > 1 or methods[0].receiver is None)


def acquire(model, plan, node, receiver):
    from .native_classes import shape

    if node.attr not in NAMES:
        return None
    key = plan.index, id(node)
    sites = model.__dict__.setdefault('int_bit_method_attributes', set())
    sites.discard(key)
    methods = [_method(kind, node.attr) for kind in alternatives(shape(receiver))]
    if any(method is None for method in methods):
        return None
    result = model.cell(plan, node)
    for method in methods:
        model.namespace.contribute(result, model.cell_for_kind(method), node, force=True)
    sites.add(key)
    return result


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project

    if (emitter.plan.index, id(node)) not in getattr(emitter.model, 'int_bit_method_attributes', ()):
        return None
    before, receiver = emitter.capture(emitter.expression(node.value))

    def retain(kind, code):
        method = _method(kind, node.attr)
        payload = '(' + code + ').clone()' if method.receiver is not None else '{let _=&(' + code + ');()}'
        return emitter.coerce(Expression(payload, method), wanted, node)

    return Expression('{' + before + project(receiver.kind, receiver.code, retain) + '}', wanted)


def binding_error(name, count, keywords):
    if keywords:
        return f'TypeError: int.{name}() takes no keyword arguments'
    if count:
        return f'TypeError: int.{name}() takes no arguments ({count} given)'
    return None


def _integer(kind):
    from .native_int_enum import EnumMember
    return kind in INTEGERS or isinstance(kind, EnumMember)


def analyze_call(model, plan, node, method, positional, keywords):
    from .native_classes import shape

    identity = ('int_bit_method_call', method)
    if method.receiver is not None:
        valid = binding_error(method.name, len(positional), keywords) is None
        may_fail = not valid
    elif positional:
        kinds = alternatives(shape(positional[0]))
        if kinds == (None,) and not model.final:
            return model.cell(plan, node, identity=identity)
        valid = binding_error(method.name, len(positional) - 1, keywords) is None and any(map(_integer, kinds))
        may_fail = not valid or not all(map(_integer, kinds))
    else:
        valid = False
        may_fail = True
    if may_fail:
        model.exceptions.require(node)
    return model.cell(plan, node, 'int' if valid else EMPTY, identity=identity)


def value_code(emitter, receiver, name):
    """Use the same native arithmetic for immediate and retained calls."""
    if receiver.kind == 'wide':
        return f'(({receiver.code}).{name}() as NativeInt)'
    value = emitter.number(receiver)
    if emitter.model.integer == 'bigint':
        return f'class_from_usize(({value}).{name}())'
    magnitude = f'({value}).unsigned_abs()'
    count = f'NativeInt::BITS-{magnitude}.leading_zeros()' if name == 'bit_length' else magnitude + '.count_ones()'
    return f'class_from_usize(({count})as usize)'


def emit_call(emitter, node, method, callee, positional, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_classes import Expression
    from .native_unions import project

    def fail(message):
        return _error(emitter, node, wanted, _string(message) + '.to_owned()').code

    def query(kind, code, count):
        value = Expression(code, kind)
        if not _integer(kind):
            message = _string(f"TypeError: descriptor '{method.name}' for 'int' objects doesn't apply to a '{{}}' object")
            return _error(emitter, node, wanted, f'format!({message},{_type_name(emitter, value, node)})').code
        failure = binding_error(method.name, count, keywords)
        if failure is not None:
            return fail(failure)
        return emitter.coerce(Expression(value_code(emitter, value, method.name), 'int'), wanted, node)

    if method.receiver is not None:
        return query(method.receiver, callee, len(positional))
    if not positional:
        return fail(f'TypeError: unbound method int.{method.name}() needs an argument')
    receiver = positional[0]
    return project(receiver.kind, receiver.code, lambda kind, code: query(kind, code, len(positional) - 1))


def compare(operator, left, right, node):
    from .native_classes import ClassUnsupported

    a, b = left.kind, right.kind
    if not (isinstance(a, BitMethod) or isinstance(b, BitMethod)):
        return None
    if not isinstance(operator, (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)):
        return None
    similar = isinstance(a, BitMethod) and isinstance(b, BitMethod) and a.name == b.name
    if similar and a.receiver is not None and b.receiver is not None:
        raise ClassUnsupported(node, 'comparing saved int bit methods needs the actual method and receiver object identities',
                               proof='builtin bound method identity')
    equal = similar and a.receiver is None and b.receiver is None
    return str(not equal if isinstance(operator, (ast.IsNot, ast.NotEq)) else equal).lower()


def _mixed(kind, name):
    """A union of integers and floats: float has no int bit methods."""
    from .native_unions import union_kind
    kinds = alternatives(kind)
    return (name in NAMES and union_kind(kind) and 'float' in kinds
            and any(part in INTEGERS for part in kinds) and all(part in INTEGERS or part == 'float' for part in kinds))


def analyze_mixed_receiver(model, plan, node, kind, name, arguments, keywords):
    if not _mixed(kind, name):
        return None
    model.exceptions.require(node)
    valid = not arguments and not keywords
    return model.cell(plan, node, 'int' if valid else EMPTY)


def emit_mixed_receiver(emitter, node, receiver, name, arguments, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression
    from .native_unions import project
    if not _mixed(receiver.kind, name):
        return None

    def branch(kind, code):
        if kind == 'float':
            return _error(emitter, node, wanted, _string(f"AttributeError: 'float' object has no attribute '{name}'") + '.to_owned()').code
        failure = binding_error(name, len(arguments), keywords)
        if failure is not None:
            return _error(emitter, node, wanted, _string(failure) + '.to_owned()').code
        return emitter.coerce(Expression(value_code(emitter, Expression('(' + code + ').clone()', kind), name), 'int'), wanted, node)

    return project(receiver.kind, receiver.code, branch)
