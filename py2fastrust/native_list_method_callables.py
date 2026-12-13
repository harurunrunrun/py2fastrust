"""Captured builtin sequence ``__getitem__`` methods (list, array, tuple) with receiver identity.

The bound method keeps the same list or array object: a later item store is seen by a
later call, exactly as CPython's method-wrapper does. Its value is the list
or array handle itself; calling it indexes the sequence with Python's index protocol.
"""
import ast
from dataclasses import dataclass

from .native_types import EMPTY, ListType, alternatives

_INTEGRAL_INDICES = frozenset({'int', 'bool', 'int_bool'})
_INVALID_INDICES = frozenset({'none', 'float', 'complex', 'str', 'bytes', 'list', 'tuple', 'tuple_sequence'})


@dataclass(frozen=True)
class SequenceItemMethod:
    receiver: object
    _native_sequence_item_method = True
    _native_stored_reference = True
    _native_reference_cloneable = True
    @property
    def _native_python_type_name(self):
        return 'builtin_function_or_method' if type(self.receiver) is ListType else 'method-wrapper'

    @property
    def _native_kind_tag(self):
        from .native_types import kind_tag
        return 'sequence_getitem_' + kind_tag(self.receiver)

    @property
    def _native_owned_kinds(self):return (self.receiver,)


@dataclass
class Invocation:
    result: object
    error: str | None = None


def is_method(kind):return isinstance(kind, SequenceItemMethod)


def supports(receiver, name):
    from .native_arrays import ArrayType
    from .native_types import TupleSequenceType
    kinds = alternatives(receiver)
    return (name == '__getitem__' and bool(kinds)
            and all(type(kind) in (ListType, TupleSequenceType) or isinstance(kind, ArrayType) for kind in kinds))


def acquire(model, plan, node, receiver):
    from .native_classes import shape
    if not isinstance(node, ast.Attribute) or not supports(shape(receiver), node.attr):return None
    kinds = alternatives(shape(receiver))
    result = model.cell(plan, node)
    from .native_class_globals import complete
    # The method kind snapshots its receiver type; wait until that type is final.
    if not complete(shape(receiver)) and not model.final:return model.remember(plan, node, result)
    for kind in kinds:model.contribute(result, model.cell_for_kind(SequenceItemMethod(kind)), node)
    return model.remember(plan, node, result)


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project
    if not isinstance(node, ast.Attribute) or node.attr != '__getitem__':return None
    choices = alternatives(wanted)
    if not choices or not all(is_method(kind) for kind in choices):return None
    setup, receiver = emitter.capture(emitter.expression(node.value))
    def branch(kind, code):
        return emitter.coerce(Expression('(' + code + ').clone()', SequenceItemMethod(kind)), wanted, node)
    return Expression('{' + setup + project(receiver.kind, receiver.code, branch) + '}', wanted)


def analyze_call(model, plan, node, kind, positional, keywords):
    from .native_classes import Cell, ClassUnsupported, domain, shape
    result = model.cell(plan, node, identity=('sequence_getitem_call', kind))
    if keywords or len(positional) != 1:
        count = len(positional) + len(keywords)
        model.contribute(result, Cell(EMPTY), node)
        if type(kind.receiver) is ListType:
            message = ('TypeError: list.__getitem__() takes no keyword arguments' if keywords
                       else f'TypeError: list.__getitem__() takes exactly one argument ({count} given)')
        else:
            message = ('TypeError: wrapper __getitem__() takes no keyword arguments' if keywords
                       else f'TypeError: expected 1 argument, got {count}')
        return Invocation(result, message)
    indices = alternatives(shape(positional[0]))
    for index in indices:
        if index is not None and domain(index) not in _INTEGRAL_INDICES | _INVALID_INDICES:
            raise ClassUnsupported(node, 'captured __getitem__ with this argument needs its slice or __index__ protocol; builtin integer indices are implemented',
                                   types=(('index', index),), proof='captured native sequence index')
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

    from .native_types import TupleSequenceType

    def select(index_kind, code):
        index = Expression('(' + code + ').clone()', index_kind)
        if type(kind.receiver) is TupleSequenceType:
            if index_kind not in _INTEGRAL_INDICES:
                name = _type_name(emitter, index, node)
                return _error(emitter, node, wanted, f'format!("TypeError: tuple indices must be integers or slices, not {{}}",{name})').code
            offset = emitter.at(f'class_index(&({emitter.number(index)}),({callee}).len()).map_err(|error|class_index_error(error,"IndexError: tuple index out of range"))', node)
            item = Expression(f'({callee}).as_slice()[{offset}].clone()', kind.receiver.element)
            return emitter.coerce(item, wanted, node)
        if type(kind.receiver) is not ListType:
            if index_kind not in _INTEGRAL_INDICES:
                message = _string('TypeError: array indices must be integers') + '.to_owned()'
                return _error(emitter, node, wanted, message).code
            from .native_arrays import emit_index
            owner = Expression('(' + callee + ')', kind.receiver)
            return emit_index(emitter, node, owner, index, wanted).code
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
    kind = left.kind if is_method(left.kind) else right.kind
    noun = 'list' if type(kind.receiver) is ListType else 'array'
    raise ClassUnsupported(node, f'comparing a captured {noun}.__getitem__ method needs its method-wrapper identity adapter', proof='captured sequence method observer')
