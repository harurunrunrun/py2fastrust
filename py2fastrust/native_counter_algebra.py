"""Counter ``+ - | &`` and rich comparisons between two Counters, following Lib/collections/__init__.py (3.14).

Comparisons treat a missing key as a zero count: == and <= / >= test every key
of both operands in turn (left items first); < and > also require inequality.

Each operator builds a new Counter. The left operand's items are visited
first in insertion order, combining each count with the right operand's count
(a missing key counts as zero without being inserted) and keeping only
positive results. The right operand's items whose keys are absent from the
left operand follow: + and | keep positive counts, - keeps the negation of
negative counts, and & adds nothing.
"""
import ast

OPERATORS = (ast.Add, ast.Sub, ast.BitOr, ast.BitAnd)


def _counter_kinds(value):
    from .native_classes import shape
    from .native_class_mappings import mapping_kind
    from .native_types import alternatives
    kinds = alternatives(shape(value))
    if kinds and all(mapping_kind(kind) and kind.record.flavor == 'Counter' for kind in kinds):
        return kinds
    return None


def analyze(model, plan, node, operator, left, right, identity):
    from .native_classes import Cell
    if isinstance(node, ast.AugAssign) and isinstance(operator, (ast.Sub, ast.Add)):
        # __iadd__/__isub__: update self[elem] for every item of other, then _keep_positive().
        return _analyze_inplace_subtract(model, plan, node, left, right)
    if not isinstance(node, ast.BinOp) or not isinstance(operator, OPERATORS):
        return None
    first, second = _counter_kinds(left), _counter_kinds(right)
    if first is None or second is None:
        return None
    record = model.mappings.record(plan, node, 'dict', 'counter_operator', flavor='Counter')
    record.operands = (left, right)
    for kind in first + second:
        model.mappings.contribute_key(record, kind.record.key, node)
        # & and | keep the chosen count object; + keeps counts of keys missing from the left.
        if not isinstance(operator, ast.Sub):model.contribute(record.value, kind.record.value, node)
    model.contribute(record.value, Cell('int'), node)
    return model.cell(plan, node, record.kind, identity=identity)


def _inplace_source_kinds(kind):
    from .native_class_mappings import mapping_kind
    from .native_types import alternatives

    kinds = alternatives(kind)
    return kinds if all(mapping_kind(item) and item.record.flavor in {'Counter', 'dict'}
                        and item.record.category == 'dict' for item in kinds) else ()


def _analyze_inplace_subtract(model, plan, node, left, right):
    from .native_classes import Cell, ClassUnsupported, shape
    from .native_types import EmptyType

    targets, sources = _counter_kinds(left), _inplace_source_kinds(shape(right))
    if not targets or not sources:
        return None
    operands = targets + sources
    if model.final:
        for operand in operands:
            kind = shape(operand.record.value)
            if kind not in {'int', 'bool', 'int_bool'} and not isinstance(kind, EmptyType):
                raise ClassUnsupported(node, 'in-place Counter addition and subtraction support integral counts; other numeric/count comparison protocols are not implemented',
                                       types=(('count', kind),), proof='in-place Counter count protocol')
    for target in targets:
        for source in sources:
            model.mappings.contribute_key(target.record, source.record.key, node)
        model.contribute(target.record.value, Cell('int'), node)
    model.exceptions.require(node)
    model.__dict__.setdefault('counter_inplace_sources', {})[plan.index, id(node)] = (left, right)
    return model.remember(plan, node, left)


def _count(emitter, node, code, kind):
    from .native_classes import ClassUnsupported,Expression
    from .native_types import alternatives
    if 'float' in alternatives(kind):
        raise ClassUnsupported(node,'Counter arithmetic and comparison operators currently require integral counts; fractional count operators need a typed numeric result',types=(('count',kind),),proof='Counter operator count protocol')
    return emitter.coerce(Expression(code, kind), 'int', node)


def _entries(emitter, node, owner, body):
    """Visit (key, count, raw count object) of one Counter through the checked dictionary cursor."""
    from .native_classes import shape, Expression
    emitter.model.mappings.views.require_positions(owner.kind, node)
    record = owner.kind.record
    cursor, item, key, value = (emitter.fresh() for _ in range(4))
    pull = emitter.at(cursor + '.next(|key,value|(key.clone(),value.clone()))', node)
    return ('{let mut ' + cursor + '=ClassMappingCursor::new((' + owner.code + ').clone());loop{let Some(' + item + ')=(' + pull
            + ')else{break;};let (' + key + ',' + value + ')=' + item + ';'
            + body(key, shape(record.key), _count(emitter, node, value + '.clone()', shape(record.value)), Expression(value, shape(record.value))) + '}}')


def _combine(emitter, node, operator, result, left, right):
    from .native_classes import Expression, shape
    from .native_primitive_ops import emit as primitive
    zero = Expression(emitter.literal(0), 'int', 0)

    def positive(code):
        return emitter.comparison(ast.Gt(), Expression(code + '.clone()', 'int'), zero, node)

    def store(key, key_kind, count, kind='int'):
        return emitter.model.mappings._set(emitter, node, result, Expression(key, key_kind), Expression(count, kind))

    def own(key, key_kind, count, raw):
        current, other, combined = emitter.fresh(), emitter.fresh(), emitter.fresh()
        if isinstance(operator, (ast.Add, ast.Sub)):
            lookup = emitter.model.mappings.emit_get(emitter, node, right, Expression(key + '.clone()', key_kind), 'int').code
            value = primitive(emitter, operator, Expression(current + '.clone()', 'int'), Expression(other + '.clone()', 'int'), node, 'int').code
            return ('let ' + current + '=' + count + ';let ' + other + '=' + lookup + ';let ' + combined + '=' + value + ';'
                    + 'if ' + positive(combined) + '{' + store(key, key_kind, combined) + '}')
        # __or__ keeps the larger count object, __and__ the smaller; ties keep the left one.
        kind = shape(result.kind.record.value)
        other_kind = shape(right.kind.record.value)
        lookup = emitter.model.mappings.emit_get(emitter, node, right, Expression(key + '.clone()', key_kind), other_kind).code
        mine = emitter.coerce(Expression('(' + raw.code + ').clone()', raw.kind), kind, node)
        theirs = emitter.coerce(Expression(other + '.clone()', other_kind), kind, node)
        smaller = emitter.comparison(ast.Lt(), Expression(current + '.clone()', 'int'), Expression(_count(emitter, node, other + '.clone()', other_kind), 'int'), node)
        chosen = (theirs, mine) if isinstance(operator, ast.BitOr) else (mine, theirs)
        value = 'if ' + smaller + '{' + chosen[0] + '}else{' + chosen[1] + '}'
        test = emitter.comparison(ast.Gt(), Expression(_count(emitter, node, combined + '.clone()', kind), 'int'), zero, node)
        return ('let ' + current + '=' + count + ';let ' + other + '=' + lookup + ';let ' + combined + '=' + value + ';'
                + 'if ' + test + '{' + store(key, key_kind, combined, kind) + '}')

    def extra(key, key_kind, count, raw):
        current = emitter.fresh()
        absent = '!(' + emitter.model.mappings.comparison(emitter, ast.In(), Expression(key + '.clone()', key_kind), left, node) + ')'
        if isinstance(operator, ast.Sub):
            negated = primitive(emitter, ast.Sub(), zero, Expression(current + '.clone()', 'int'), node, 'int').code
            kept = emitter.comparison(ast.Lt(), Expression(current + '.clone()', 'int'), zero, node)
            return 'let ' + current + '=' + count + ';if ' + absent + '&&' + kept + '{' + store(key, key_kind, '(' + negated + ')') + '}'
        kind = shape(result.kind.record.value)
        kept = emitter.coerce(Expression('(' + raw.code + ').clone()', raw.kind), kind, node)
        return 'let ' + current + '=' + count + ';if ' + absent + '&&' + positive(current) + '{' + store(key, key_kind, kept, kind) + '}'

    code = _entries(emitter, node, left, own)
    if not isinstance(operator, ast.BitAnd):
        code += _entries(emitter, node, right, extra)
    return code


def emit(emitter, operator, left, right, node, wanted):
    from .native_classes import Expression
    from .native_unions import project, union_kind
    if isinstance(node, ast.AugAssign) and isinstance(operator, (ast.Sub, ast.Add)):
        return _emit_inplace_subtract(emitter, operator, left, right, node, wanted)
    if not isinstance(node, ast.BinOp) or not isinstance(operator, OPERATORS):
        return None
    record = emitter.model.mappings.sites.get((emitter.plan.index, id(node), 'dict', 'Counter'))
    if record is None or _counter_kinds_of(left.kind) is None or _counter_kinds_of(right.kind) is None:
        return None
    record.emitted = True
    first, second, result = emitter.fresh(), emitter.fresh(), emitter.fresh()
    owner = Expression(result, record.kind)

    def with_right(left_value):
        def branch(kind, code):
            return '{' + _combine(emitter, node, operator, owner, left_value, Expression('(' + code + ')', kind)) + '}'
        return project(right.kind, second, branch) if union_kind(right.kind) else branch(right.kind, second)

    def with_left(kind, code):
        return with_right(Expression('(' + code + ')', kind))
    body = project(left.kind, first, with_left) if union_kind(left.kind) else with_left(left.kind, first)
    code = ('{let ' + first + '=(' + left.code + ').clone();let ' + second + '=(' + right.code + ').clone();let ' + result + '='
            + emitter.model.mappings._new(emitter, record) + ';' + body + ';' + result + '}')
    return Expression(emitter.coerce(Expression(code, record.kind), wanted, node), wanted)


def _emit_inplace_subtract(emitter, operator, left, right, node, wanted):
    from .native_class_mappings import canonical
    from .native_classes import Expression, shape
    from .native_primitive_ops import emit as primitive
    from .native_unions import project

    if not _counter_kinds_of(left.kind) or not _inplace_source_kinds(right.kind):
        return None
    target, source = emitter.fresh(), emitter.fresh()

    def update(owner, other):
        def subtract(key, kind, amount, _raw):
            token = Expression(key, kind)
            current = emitter.fresh()
            lookup = emitter.model.mappings.emit_get(emitter, node, owner,
                                                      Expression(key + '.clone()', kind), 'int')
            count = primitive(emitter, operator, Expression(current, 'int'), Expression(amount, 'int'), node, 'int')
            store = emitter.model.mappings._set(emitter, node, owner, token, count)
            return f'let {current}={lookup.code};{store}'

        return _entries(emitter, node, other, subtract)

    def remove_nonpositive(owner):
        pending, key, data = (emitter.fresh() for _ in range(3))
        key_kind = shape(owner.kind.record.key)

        def keep_removal(key, kind, count, _raw):
            saved = canonical(emitter, Expression(key, kind), wanted=key_kind)
            reserve = emitter.at(f'{pending}.try_reserve(1).map_err(|_|"MemoryError".to_owned())', node)
            return f'if ({count})<={emitter.literal(0)}{{{reserve};{pending}.push({saved});}}'

        collect = _entries(emitter, node, owner, keep_removal)
        return (f'let mut {pending}=Vec::new();{collect}let mut {data}=({owner.code}).borrow_mut();'
                f'for {key} in {pending}{{{data}.delete(&{key});}}')

    def apply(kind, code):
        owner = Expression(code, kind)
        operations = project(right.kind, source,
                             lambda other, text: update(owner, Expression(text, other)))
        return '{' + operations + ';' + remove_nonpositive(owner) + '}'

    operations = project(left.kind, target, apply)
    result = f'{{let {target}=({left.code}).clone();let {source}=({right.code}).clone();{operations};{target}}}'
    return Expression(emitter.coerce(Expression(result, left.kind), wanted, node), wanted)


def _counter_kinds_of(kind):
    from .native_class_mappings import mapping_kind
    from .native_types import alternatives
    kinds = alternatives(kind)
    if kinds and all(mapping_kind(item) and item.record.flavor == 'Counter' for item in kinds):
        return kinds
    return None


def analyze_unary(model, plan, node, value):
    """+counter keeps positive counts; -counter keeps the negation of negative counts."""
    from .native_classes import Cell
    if not isinstance(node.op, (ast.UAdd, ast.USub)) or _counter_kinds(value) is None:return None
    # A fresh Counter filled only by insertions while visiting its operand.
    record = model.mappings.record(plan, node, 'dict', 'counter_operator', flavor='Counter')
    record.operands = (value,)
    for kind in _counter_kinds(value):
        model.mappings.contribute_key(record, kind.record.key, node)
        if isinstance(node.op, ast.UAdd):model.contribute(record.value, kind.record.value, node)
    model.contribute(record.value, Cell('int'), node)
    return model.cell(plan, node, record.kind)


def emit_unary(emitter, node, value, wanted):
    from .native_classes import Expression
    from .native_unions import project, union_kind
    from .native_primitive_ops import emit as primitive
    if not isinstance(node.op, (ast.UAdd, ast.USub)) or _counter_kinds_of(value.kind) is None:return None
    record = emitter.model.mappings.sites.get((emitter.plan.index, id(node), 'dict', 'Counter'))
    if record is None:return None
    record.emitted = True
    source, result = emitter.fresh(), emitter.fresh()
    owner = Expression(result, record.kind)
    zero = Expression(emitter.literal(0), 'int', 0)

    def keep(key, key_kind, count, raw):
        current = emitter.fresh()
        held = Expression(current + '.clone()', 'int')
        if isinstance(node.op, ast.UAdd):
            # __pos__ keeps the positive count objects themselves.
            test, stored = emitter.comparison(ast.Gt(), held, zero, node), Expression('(' + raw.code + ').clone()', raw.kind)
        else:
            test = emitter.comparison(ast.Lt(), held, zero, node)
            stored = Expression('(' + primitive(emitter, ast.Sub(), zero, Expression(current + '.clone()', 'int'), node, 'int').code + ')', 'int')
        store = emitter.model.mappings._set(emitter, node, owner, Expression(key, key_kind), stored)
        return 'let ' + current + '=' + count + ';if ' + test + '{' + store + '}'

    def branch(kind, code):
        return '{' + _entries(emitter, node, Expression('(' + code + ')', kind), keep) + '}'
    body = project(value.kind, source, branch) if union_kind(value.kind) else branch(value.kind, source)
    code = ('{let ' + source + '=(' + value.code + ').clone();let ' + result + '=' + emitter.model.mappings._new(emitter, record) + ';'
            + body + ';' + result + '}')
    return Expression(emitter.coerce(Expression(code, record.kind), wanted, node), wanted)


COMPARISONS = {ast.Eq: ast.Eq, ast.NotEq: ast.Eq, ast.LtE: ast.LtE, ast.Lt: ast.LtE, ast.GtE: ast.GtE, ast.Gt: ast.GtE}


def comparison(emitter, operator, left, right, node):
    """Counter.__eq__/__ne__/__le__/__lt__/__ge__/__gt__ between two Counters."""
    from .native_classes import Expression
    from .native_class_mappings import mapping_kind
    if type(operator) not in COMPARISONS:return None
    if not all(mapping_kind(side.kind) and side.kind.record.flavor == 'Counter' for side in (left, right)):return None
    a, b = emitter.fresh(), emitter.fresh()
    A, B = Expression(a, left.kind), Expression(b, right.kind)

    def every(test_operator):
        label = 'counter_compare_' + emitter.fresh()

        def check(owner_is_left):
            def body(key, key_kind, count, raw):
                current, other = emitter.fresh(), emitter.fresh()
                lookup = emitter.model.mappings.emit_get(emitter, node, B if owner_is_left else A, Expression(key + '.clone()', key_kind), 'int').code
                first, second = (current, other) if owner_is_left else (other, current)
                test = emitter.comparison(test_operator(), Expression(first + '.clone()', 'int'), Expression(second + '.clone()', 'int'), node)
                return 'let ' + current + '=' + count + ';let ' + other + '=' + lookup + ';if !(' + test + '){break \'' + label + ' false;}'
            return body
        return "'" + label + ':{' + _entries(emitter, node, A, check(True)) + _entries(emitter, node, B, check(False)) + 'true}'
    test = every(COMPARISONS[type(operator)])
    if isinstance(operator, (ast.Lt, ast.Gt)):
        test = '(' + test + ')&&!(' + every(ast.Eq) + ')'
    code = '{let ' + a + '=(' + left.code + ').clone();let ' + b + '=(' + right.code + ').clone();' + test + '}'
    return '!(' + code + ')' if isinstance(operator, ast.NotEq) else code
