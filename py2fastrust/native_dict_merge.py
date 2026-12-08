"""PEP 584 dict merging: ``a | b`` and ``a |= b`` for dict and defaultdict operands.

dict_or copies the left dict and updates the copy with the right one. A
defaultdict left operand keeps its default_factory (defaultdict.__or__ copies
self). A defaultdict right operand of a plain dict wins through its reflected
__ror__ (a subclass overriding the reflected method is tried first), which
builds a defaultdict with the right factory, inserts the left items and then
the right items. ``|=`` updates the left mapping in place and keeps its
identity. Counter operands are left to their own operators.
"""
import ast

FLAVORS = frozenset({'dict', 'defaultdict'})


def _records(kind):
    from .native_class_mappings import mapping_kind
    from .native_types import alternatives
    kinds = alternatives(kind)
    if kinds and all(mapping_kind(item) and item.record.category == 'dict' and item.record.flavor in FLAVORS for item in kinds):
        return [item.record for item in kinds]
    return None


def _sites(model):
    if not hasattr(model, 'dict_merge_sites'):model.dict_merge_sites = {}
    return model.dict_merge_sites


def analyze(model, plan, node, operator, left, right, identity):
    from .native_classes import shape, ClassUnsupported
    if not isinstance(operator, ast.BitOr):return None
    first, second = shape(left), shape(right)
    lefts = _records(first) if first is not None else None
    rights = _records(second) if second is not None else None
    if lefts is None and rights is None:return None
    if lefts is None or rights is None:
        if (first is None or second is None) and not model.final:return model.cell(plan, node, identity=identity)
        return None
    mappings = model.mappings
    if isinstance(node, ast.AugAssign):
        for owner in lefts:
            for other in rights:
                mappings.contribute_key(owner, other.key, node)
                model.contribute(owner.value, other.value, node)
        _sites(model)[(plan.index, id(node))] = ('inplace', None)
        return left
    left_flavors = {record.flavor for record in lefts}
    right_flavors = {record.flavor for record in rights}
    if len(left_flavors) != 1 or (left_flavors == {'dict'} and len(right_flavors) != 1):
        raise ClassUnsupported(node, 'merging dict alternatives with different flavors needs per-alternative result mappings; that dispatch is not implemented',
                               types=(('left', first), ('right', second)), proof='dict merge result flavor')
    if left_flavors == {'defaultdict'}:flavor, side = 'defaultdict', 'left'
    elif right_flavors == {'defaultdict'}:flavor, side = 'defaultdict', 'right'
    else:flavor, side = 'dict', None
    record = mappings.record(plan, node, 'dict', 'merge', flavor=flavor)
    record.operands = (left, right)
    if side is not None:
        for source in (lefts if side == 'left' else rights):mappings.defaultdicts.copy_record(record, source, node)
    for source in lefts + rights:
        mappings.contribute_key(record, source.key, node)
        model.contribute(record.value, source.value, node)
    _sites(model)[(plan.index, id(node))] = (flavor, side)
    return model.cell(plan, node, record.kind, identity=identity)


def _insert_all(emitter, node, target, source):
    """Insert a snapshot of every (key, value) of ``source`` into ``target`` (dict_merge order)."""
    from .native_classes import Expression, shape
    from .native_unions import project, union_kind

    def branch(kind, code):
        items, key, value, read = (emitter.fresh() for _ in range(4))
        stored = emitter.model.mappings._set(emitter, node, target, Expression(key, shape(kind.record.key)), Expression(value, shape(kind.record.value)))
        return ('{let ' + items + ':Vec<_>={let ' + read + '=(' + code + ').borrow();' + read + '.entries.iter().map(|(' + key + ',' + value + ')|(' + key + '.clone(),'
                + value + '.clone())).collect()};for (' + key + ',' + value + ') in ' + items + '.iter(){' + stored + '}}')
    return project(source.kind, source.code, branch) if union_kind(source.kind) else branch(source.kind, source.code)


def emit(emitter, operator, left, right, node, wanted):
    from .native_classes import Expression, shape
    from .native_unions import project, union_kind
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site is None or not isinstance(operator, ast.BitOr):return None
    flavor, side = site
    a, b = emitter.fresh(), emitter.fresh()
    setup = 'let ' + a + '=(' + left.code + ').clone();let ' + b + '=(' + right.code + ').clone();'
    A, B = Expression(a, left.kind), Expression(b, right.kind)
    if flavor == 'inplace':
        def update(kind, code):
            return '{' + _insert_all(emitter, node, Expression('(' + code + ')', kind), B) + '}'
        body = project(left.kind, a, update) if union_kind(left.kind) else update(left.kind, a)
        return Expression('{' + setup + body + ';' + a + '}', left.kind)
    record = emitter.model.mappings.sites[(emitter.plan.index, id(node), 'dict', flavor)]
    record.emitted = True
    result = emitter.fresh()
    target = Expression(result, record.kind)
    if side is None:
        created = emitter.model.mappings._new(emitter, record)
    else:
        owner = A if side == 'left' else B
        factory = emitter.fresh()

        def read_factory(kind, code):
            value = Expression('(' + code + ').factory.borrow().clone()', shape(kind.record.default_factory))
            return emitter.coerce(value, shape(record.default_factory), node)
        held = project(owner.kind, owner.code, read_factory) if union_kind(owner.kind) else read_factory(owner.kind, owner.code)
        setup += 'let ' + factory + '=' + held + ';'
        created = emitter.model.mappings.defaultdicts.new(emitter, record, Expression(factory, shape(record.default_factory)))
    code = '{' + setup + 'let ' + result + '=' + created + ';' + _insert_all(emitter, node, target, A) + _insert_all(emitter, node, target, B) + result + '}'
    return Expression(emitter.coerce(Expression(code, record.kind), wanted, node), wanted)
