"""Bound methods of a list read as values, such as ``push = stack.append``.

The method value keeps the same list object, so its value is the list handle
itself. Each acquisition site remembers the receiver's analysis cell: a call
through the method value contributes to that list's element type exactly as
the direct ``stack.append(x)`` call does, and lowers through the same typed
sequence operations.
"""
import ast
from dataclasses import dataclass, field

from .native_types import EMPTY, ListType, alternatives

# list.sort needs a retained key callable; it stays on the direct call path.
NAMES = frozenset({'append', 'extend', 'insert', 'remove', 'clear', 'reverse', 'copy', 'pop', 'index', 'count'})


@dataclass(frozen=True)
class ListMethod:
    name: str
    site: int
    # The receiver's analysis cell; the method identity is its site.
    cell: object = field(compare=False, hash=False, repr=False)
    _native_list_bound_method = True
    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_python_type_name = 'builtin_function_or_method'

    @property
    def _native_kind_tag(self):
        from .native_types import kind_tag
        return 'list_method_' + self.name + '_' + str(self.site)

    @property
    def receiver(self):
        from .native_classes import shape
        return shape(self.cell)

    @property
    def _native_owned_kinds(self):return (self.receiver,)


@dataclass
class Invocation:
    result: object
    method: object
    error: str | None = None


def is_method(kind):return isinstance(kind, ListMethod)


def _sites(model):
    sites = getattr(model, 'list_bound_method_sites', None)
    if sites is None:
        sites = model.list_bound_method_sites = {}
    return sites


def acquire(model, plan, node, receiver):
    from .native_classes import shape
    if not isinstance(node, ast.Attribute) or node.attr not in NAMES:return None
    kinds = alternatives(shape(receiver))
    if len(kinds) != 1 or type(kinds[0]) is not ListType:return None
    sites = _sites(model)
    key = (plan.index, id(node))
    if key not in sites:sites[key] = len(sites)
    return model.remember(plan, node, model.cell_for_kind(ListMethod(node.attr, sites[key], receiver)))


def _receiver(model, kind):
    return kind.cell


def read(emitter, node, wanted):
    from .native_classes import Expression
    if not isinstance(node, ast.Attribute):return None
    choices = alternatives(wanted)
    if not choices or not all(is_method(kind) for kind in choices):return None
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site is None:return None
    setup, receiver = emitter.capture(emitter.expression(node.value))
    current = next((kind for kind in choices if kind.site == site), None)
    if current is None:return None
    if receiver.kind != current.receiver:receiver = Expression(emitter.coerce(receiver, current.receiver, node), current.receiver)
    value = Expression('(' + receiver.code + ').clone()', current)
    return Expression('{' + setup + emitter.coerce(value, wanted, node) + '}', wanted)


def arity_error(name, count):
    """CPython's message for a wrong positional count, or None."""
    def plural(number):return 'argument' if number == 1 else 'arguments'
    if name in {'append', 'count'} and count != 1:
        return f'TypeError: list.{name}() takes exactly one argument ({count} given)'
    if name in {'clear', 'reverse', 'copy'} and count:
        return f'TypeError: list.{name}() takes no arguments ({count} given)'
    if name == 'pop' and count > 1:
        return f'TypeError: pop expected at most 1 argument, got {count}'
    if name == 'index' and not 1 <= count <= 3:
        bound = 'at least 1 argument' if count < 1 else 'at most 3 arguments'
        return f'TypeError: index expected {bound}, got {count}'
    return None


def analyze_call(model, plan, node, kind, positional, keywords, environment):
    from .native_classes import Cell, ClassUnsupported
    from .native_sequence_plans import sequence_method, bind_error
    from .call_semantics import CallBindingError
    method = bind_error(sequence_method(kind.receiver, kind.name), len(positional), keywords)
    receiver = _receiver(model, kind)
    identity = ('list_bound_method', kind)
    if method.error:
        return Invocation(model.cell(plan, node, 'none', identity=identity), method, method.error)
    if keywords:
        return Invocation(model.cell(plan, node, 'none', identity=identity), method,
                          'TypeError: list.' + kind.name + '() takes no keyword arguments')
    defaults = {name:Cell('none' if value is None else 'bool' if type(value) is bool else 'int') for name, value in method.defaults}
    failure = arity_error(kind.name, len(positional))
    if failure:
        return Invocation(model.cell(plan, node, 'none', identity=identity), method, failure)
    try:bound = method.signature.bind([receiver] + list(positional), (), defaults).by_name
    except CallBindingError:
        raise ClassUnsupported(node, 'calling a bound list.' + kind.name + ' with this argument count needs its CPython arity error; matching arities are implemented',
                               proof='bound list method arity error') from None
    item = receiver.root().args[0]
    if method.name in {'count', 'index', 'remove'}:
        from .native_float_identity import require as require_float_identity
        require_float_identity(model, plan, node, 'sequence_search', receiver)
    if method.name == 'append':model.contribute(item, bound['value'], node)
    elif method.name == 'insert' and bound['index'].root().tag in {None, 'int', 'bool', 'int_bool', 'union'}:
        model.contribute(item, bound['value'], node)
    elif method.name == 'extend':
        from .native_list_extend import analyze as analyze_extend
        analyze_extend(model, plan, node, receiver, bound['iterable'], environment, identity=identity)
    if method.result == 'copy':return Invocation(model.cell(plan, node, 'list', (item,), identity=identity), method)
    if method.result == 'element':
        result = model.cell(plan, node, identity=identity)
        model.contribute(result, item, node)
        return Invocation(result, method)
    return Invocation(model.cell(plan, node, method.result, identity=identity), method)


def emit_call(emitter, node, kind, record, callee, positional, keywords, wanted):
    from .native_classes import Expression
    from .native_class_builtins import _error
    from .native import _string
    if record.error and record.method.error is None:
        return _error(emitter, node, wanted, _string(record.error) + '.to_owned()')
    from .native_sequence_storage import capture_shared
    from .native_sequence_methods import lower
    method = record.method
    adapter = emitter.sequence_adapter(node)
    storage = capture_shared(adapter, Expression('(' + callee + ').clone()', kind.receiver))
    names = [name for name in method.signature.parameters if name != 'self']
    bound = {name:value for name, value in zip(names, positional)}
    if method.error:
        bound = {'argument_' + str(index):value for index, value in enumerate(positional)}
    result = None
    if method.name == 'extend' and not method.error:
        from .native_list_extend import emit as emit_extend
        result = emit_extend(emitter, node, storage, bound['iterable'])
    if result is None:result = lower(adapter, storage, method, bound, node, {}, sort_key=None)
    temporary = emitter.fresh()
    return emitter.encoded('{' + ''.join(storage.setup) + 'let ' + temporary + '=' + result.code + ';' + temporary + '}', result.kind, wanted, node)
