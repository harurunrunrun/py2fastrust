"""Captured ``list.__getitem__`` bound methods with their receiver identity.

The bound method keeps the same list object: a later item store is seen by a
later call, exactly as CPython's method-wrapper does. Its value is the list
handle itself; calling it indexes the list with Python's index protocol.
"""
import ast
from dataclasses import dataclass

from .native_types import EMPTY, ListType, alternatives

_INTEGRAL_INDICES = frozenset({'int', 'bool', 'int_bool'})
_INVALID_INDICES = frozenset({'none', 'float', 'complex', 'str', 'bytes', 'list', 'tuple', 'tuple_sequence'})


@dataclass(frozen=True)
class ListItemMethod:
    receiver: object
    _native_list_item_method = True
    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_python_type_name = 'builtin_function_or_method'

    @property
    def _native_kind_tag(self):
        from .native_types import kind_tag
        return 'list_getitem_' + kind_tag(self.receiver)

    @property
    def _native_owned_kinds(self):return (self.receiver,)


@dataclass
class Invocation:
    result: object
    error: str | None = None


def is_method(kind):return isinstance(kind, ListItemMethod)


def acquire(model, plan, node, receiver):
    from .native_classes import shape
    if not isinstance(node, ast.Attribute) or node.attr != '__getitem__':return None
    kinds = alternatives(shape(receiver))
    if not kinds or not all(type(kind) is ListType for kind in kinds):return None
    result = model.cell(plan, node)
    for kind in kinds:model.contribute(result, model.cell_for_kind(ListItemMethod(kind)), node)
    return model.remember(plan, node, result)


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project
    if not isinstance(node, ast.Attribute) or node.attr != '__getitem__':return None
    choices = alternatives(wanted)
    if not choices or not all(is_method(kind) for kind in choices):return None
    setup, receiver = emitter.capture(emitter.expression(node.value))
    def branch(kind, code):
        return emitter.coerce(Expression('(' + code + ').clone()', ListItemMethod(kind)), wanted, node)
    return Expression('{' + setup + project(receiver.kind, receiver.code, branch) + '}', wanted)


def analyze_call(model, plan, node, kind, positional, keywords):
    from .native_classes import Cell, ClassUnsupported, domain, shape
    result = model.cell(plan, node, identity=('list_getitem_call', kind))
    if keywords or len(positional) != 1:
        count = len(positional) + len(keywords)
        model.contribute(result, Cell(EMPTY), node)
        message = ('TypeError: list.__getitem__() takes no keyword arguments' if keywords
                   else f'TypeError: list.__getitem__() takes exactly one argument ({count} given)')
        return Invocation(result, message)
    indices = alternatives(shape(positional[0]))
    for index in indices:
        if index is not None and domain(index) not in _INTEGRAL_INDICES | _INVALID_INDICES:
            raise ClassUnsupported(node, 'list.__getitem__ with this argument needs its slice or __index__ protocol; integer indices are implemented', types=(('index', index),), proof='captured list item index')
    if any(index in _INTEGRAL_INDICES for index in indices):
        model.contribute(result, model.cell_for_kind(kind.receiver.element), node)
    elif None not in indices:
        model.contribute(result, Cell(EMPTY), node)
    return Invocation(result)


def emit_call(emitter, node, kind, record, callee, positional, keywords, wanted):
    from .native_classes import Expression
    from .native_class_builtins import _error, _type_name
    from .native import _string
    if record.error:return _error(emitter, node, wanted, _string(record.error) + '.to_owned()')
    from .native_list_positions import project_element
    from .native_unions import project

    def select(index_kind, code):
        index = Expression('(' + code + ').clone()', index_kind)
        if index_kind in _INTEGRAL_INDICES:
            raw = emitter.at('class_list_get(&(' + callee + '),&(' + emitter.number(index) + '))', node)
            return project_element(emitter, raw, kind.receiver.element, wanted, node).code
        name = _type_name(emitter, index, node)
        return _error(emitter, node, wanted, f'format!("TypeError: list indices must be integers or slices, not {{}}",{name})').code

    index = positional[0]
    return Expression(project(index.kind, index.code, select), wanted)


def comparison(emitter, operator, left, right, node):
    if not (is_method(left.kind) or is_method(right.kind)):return None
    from .native_classes import ClassUnsupported
    raise ClassUnsupported(node, 'comparing a captured list.__getitem__ method needs its method-wrapper identity adapter', proof='captured list method observer')
