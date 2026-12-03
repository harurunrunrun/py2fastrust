"""Tuple concatenation and repetition on the class path.

`a + b` of two fixed tuples is a fixed tuple of both field lists. A tuple
whose length varies at one program point (for example one that grows by
`t + (x,)` in a loop) is a variable-length tuple: `NativeTuple<T>` over the
join of every item type. Fixed tuples convert to it item by item.
"""
import ast

TUPLES = frozenset({'tuple', 'tuple_sequence'})


def _items(model, value, node):
    """Item cells of a tuple-like cell, or None for another value."""
    root = value.root()
    if root.tag == 'tuple':return list(root.args)
    if root.tag == 'tuple_sequence':return [root.args[0]]
    if root.tag == 'union':
        items = []
        for choice in root.args:
            part = _items(model, choice, node)
            if part is None:return None
            items.extend(part)
        return items
    return None


def _count(value):
    return value.root().tag in {'int', 'bool', 'int_bool'}


def analyze(model, plan, node, operator, left, right, identity=None):
    from .native_classes import Cell
    if not isinstance(operator, (ast.Add, ast.Mult)):return None
    a, b = left.root(), right.root()
    if isinstance(operator, ast.Add):
        first, second = _items(model, a, node), _items(model, b, node)
        if first is None or second is None:return None
        key = (plan.index, id(node))if identity is None else (plan.index, id(node), identity)
        previous = model.constructors.get(key)
        if (a.tag == b.tag == 'tuple' and (previous is None or previous.tag == 'tuple' and len(previous.args) == len(a.args) + len(b.args))):
            return model.cell(plan, node, 'tuple', tuple(a.args) + tuple(b.args), identity=identity)
        items = first + second
    else:
        if _items(model, a, node) is not None and _count(b):items = _items(model, a, node)
        elif _items(model, b, node) is not None and _count(a):items = _items(model, b, node)
        else:return None
    if not items:return model.cell(plan, node, 'tuple', (), identity=identity)
    element = Cell()
    for item in items:model.contribute(element, item, node)
    model.materialized_tuple = True
    return model.cell(plan, node, 'tuple_sequence', (element,), identity=identity)


def _tuple_like(kind):
    from .native_types import TupleType, TupleSequenceType, alternatives
    from .native_unions import union_kind
    if union_kind(kind):return all(_tuple_like(choice)for choice in alternatives(kind))
    return isinstance(kind, (TupleType, TupleSequenceType))and not getattr(kind, '_native_named_tuple', False)


def _vector(emitter, value, element, node):
    """Rust Vec<element> of a tuple-like value's items."""
    from .native_classes import Expression
    from .native_types import TupleType
    from .native_unions import union_kind, project
    if union_kind(value.kind):
        return project(value.kind, value.code, lambda kind, code: _vector(emitter, Expression('(' + code + ').clone()', kind), element, node))
    if isinstance(value.kind, TupleType):
        owner = emitter.fresh()
        parts = [emitter.coerce(Expression('(' + owner + ').' + str(index) + '.clone()', field), element, node)
                 for index, field in enumerate(value.kind.fields)]
        return '{let ' + owner + '=' + value.code + ';vec![' + ','.join(parts) + ']}'
    item = emitter.fresh()
    converted = emitter.coerce(Expression(item + '.clone()', value.kind.element), element, node)
    return '(' + value.code + ').iter().map(|' + item + '|' + converted + ').collect::<Vec<_>>()'


def sequence_element(kind):
    from .native_types import TupleType, TupleSequenceType, union_type, alternatives
    from .native_unions import union_kind
    if union_kind(kind):return union_type(*(sequence_element(choice)for choice in alternatives(kind)))
    if isinstance(kind, TupleSequenceType):return kind.element
    return union_type(*kind.fields)if kind.fields else None


def emit(emitter, operator, left, right, node, wanted):
    from .native_classes import Expression
    from .native_types import TupleType, TupleSequenceType, union_type
    if not isinstance(operator, (ast.Add, ast.Mult)):return None
    if isinstance(operator, ast.Add):
        if not (_tuple_like(left.kind)and _tuple_like(right.kind)):return None
        if isinstance(left.kind, TupleType)and isinstance(right.kind, TupleType)and not isinstance(wanted, TupleSequenceType):
            first, second = emitter.fresh(), emitter.fresh()
            fields = [Expression('(' + first + ').' + str(index) + '.clone()', kind)for index, kind in enumerate(left.kind.fields)]
            fields += [Expression('(' + second + ').' + str(index) + '.clone()', kind)for index, kind in enumerate(right.kind.fields)]
            from .native_types import tuple_code
            kind = TupleType(tuple(field.kind for field in fields))
            code = '{let ' + first + '=' + left.code + ';let ' + second + '=' + right.code + ';' + tuple_code(field.code for field in fields) + '}'
            return Expression(emitter.coerce(Expression(code, kind), wanted, node), wanted)
        element = wanted.element if isinstance(wanted, TupleSequenceType)else union_type(*[kind for kind in (sequence_element(left.kind), sequence_element(right.kind))if kind is not None])
        if element is None:return None
        items = emitter.fresh()
        code = ('{let mut ' + items + '=' + _vector(emitter, left, element, node) + ';' + items + '.extend(' + _vector(emitter, right, element, node) + ');'
                'NativeTuple::from_vec(' + items + ')}')
    else:
        sequence, count = (left, right)if _tuple_like(left.kind)else (right, left)
        if not _tuple_like(sequence.kind)or domain_of(count.kind) not in {'int', 'bool'}:return None
        if sequence.kind == TupleType(()):
            # The count is still evaluated and checked; the result stays empty.
            checked = emitter.at('class_repetition_count(&(' + emitter.number(count) + '))', node)
            return Expression(emitter.coerce(Expression('{let _=' + sequence.code + ';let _=' + checked + ';()}', TupleType(())), wanted, node), wanted)
        element = wanted.element if isinstance(wanted, TupleSequenceType)else sequence_element(sequence.kind)
        if element is None:return None
        base, times, items = emitter.fresh(), emitter.fresh(), emitter.fresh()
        code = ('{let ' + base + '=' + _vector(emitter, sequence, element, node) + ';'
                'let ' + times + '=' + emitter.at('class_repetition_count(&(' + emitter.number(count) + '))', node) + ';'
                'let mut ' + items + '=Vec::new();if ' + times + '>0&&!' + base + '.is_empty(){'
                + emitter.at('(' + base + '.len().checked_mul(' + times + ').ok_or_else(||"MemoryError".to_owned())).and_then(|length|' + items + '.try_reserve(length).map_err(|_|"MemoryError".to_owned()))', node) + ';'
                'for _ in 0..' + times + '{' + items + '.extend(' + base + '.iter().cloned());}}NativeTuple::from_vec(' + items + ')}')
    emitter.model.materialized_tuple = True
    kind = TupleSequenceType(element)
    return Expression(emitter.coerce(Expression(code, kind), wanted, node), wanted)


def domain_of(kind):
    from .native_classes import domain
    return domain(kind)


def convert(emitter, value, kind, node):
    """A fixed or variable-length tuple value as a variable-length tuple of `kind.element`."""
    from .native_types import TupleType, TupleSequenceType
    if not isinstance(kind, TupleSequenceType)or not isinstance(value.kind, (TupleType, TupleSequenceType)):return None
    if getattr(value.kind, '_native_named_tuple', False):return None
    emitter.model.materialized_tuple = True
    return 'NativeTuple::from_vec(' + _vector(emitter, value, kind.element, node) + ')'


def widen(candidates):
    """Collapse plain tuples of several lengths into one variable-length tuple.

    A loop that grows a tuple would otherwise collect one union alternative per
    length and never reach a fixed point. Three lengths, or a growth seed (an
    empty or one-item tuple) next to a variable-length tuple, select the
    variable-length representation. Other fixed tuples next to a
    variable-length tuple stay a stable two-way union.
    """
    from .native_classes import Cell, Model, merge
    plain = [value for value in candidates if value.tag == 'tuple']
    sequences = [value for value in candidates if value.tag == 'tuple_sequence']
    if not (sequences and any(len(value.args) <= 1 for value in plain)or len({len(value.args)for value in plain}) >= 3):return candidates
    element = Cell()
    for value in plain:
        for field in value.args:element = merge(element, Model.flow_copy(field), None, allow_unresolved=True)
    for value in sequences:element = merge(element, Model.flow_copy(value.args[0]), None, allow_unresolved=True)
    rest = [value for value in candidates if value.tag not in TUPLES]
    return rest + [Cell('tuple_sequence', (element,))]


def requires_frames(unit, analysis):
    """Tuple `+` and `*` are lowered by the framed class path."""
    from .native_types import TupleType, TupleSequenceType, alternatives
    def tuple_operand(facts, operand):
        if isinstance(operand, ast.Tuple):return True
        return any(isinstance(kind, (TupleType, TupleSequenceType))for kind in alternatives(facts.expressions.get(unit.ordinal(operand))))
    nodes = [node for node in ast.walk(unit.tree)if isinstance(node, (ast.BinOp, ast.AugAssign))and isinstance(node.op, (ast.Add, ast.Mult))]
    if not nodes:return False
    for facts in analysis.scopes.values():
        for node in nodes:
            left, right = (node.left, node.right)if isinstance(node, ast.BinOp)else (node.target, node.value)
            if tuple_operand(facts, left)or tuple_operand(facts, right):return True
    return False


def widen_kind(kind):
    """The value-type form of `widen` for binding flows."""
    from .native_types import TupleType, TupleSequenceType, union_type, alternatives
    from .native_unions import union_kind
    if kind is None or not union_kind(kind):return kind
    choices = alternatives(kind)
    plain = [choice for choice in choices if type(choice) is TupleType]
    sequences = [choice for choice in choices if isinstance(choice, TupleSequenceType)]
    if not (sequences and any(len(choice.fields) <= 1 for choice in plain)or len({len(choice.fields)for choice in plain}) >= 3):return kind
    items = [field for choice in plain for field in choice.fields] + [choice.element for choice in sequences]
    rest = [choice for choice in choices if choice not in plain and choice not in sequences]
    return union_type(*rest, TupleSequenceType(union_type(*items)))
