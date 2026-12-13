"""set.difference / difference_update with iterable or several operands (Objects/setobject.c, 3.14).

``difference(it)`` for a non-set iterable is set_copy_and_difference: copy the
receiver, discard each item, then resize away excess dummies
(set_difference_update_internal). ``difference_update(*others)`` applies that
internal update for every operand in order; a set operand uses the existing
set_isub table walk. A difference with several operands whose first operand is
a set keeps its diagnostic.
"""
import ast


def _sites(model):
    if not hasattr(model, 'set_difference_iterable_sites'):model.set_difference_iterable_sites = {}
    return model.set_difference_iterable_sites


def analyze(model, plan, node, receiver, arguments, keywords, environment):
    from .native_set_algebra import _set_kinds
    from .native_classes import ClassUnsupported, Cell, shape
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ('difference', 'difference_update', 'isdisjoint', 'union')):return None
    name = node.func.attr
    if name == 'isdisjoint':return _analyze_disjoint(model, plan, node, receiver, arguments, keywords, environment)
    if name == 'union':return _analyze_union(model, plan, node, receiver, arguments, keywords, environment)
    receivers = _set_kinds(receiver, frozen=False)
    if receivers is None:return None
    if keywords or any(isinstance(argument, ast.Starred) for argument in node.args):return None
    if any(argument.root().tag is None for argument in arguments) and not model.final:return model.cell(plan, node)
    plans = []
    for index, argument in enumerate(arguments):
        if _set_kinds(argument, frozen=True) is not None:
            plans.append(None)
            continue
        source = model.iterators.source(plan, node, argument, ('set_difference', index), environment=environment)
        model.iterators.demand(plan, node, Cell(source), environment)
        plans.append(source)
    if len(arguments) == 1 and plans[0] is None:return None
    same_keys = len({shape(kind.record.key) for kind in receivers}) == 1
    if len(receivers) != 1 and not (name == 'difference' and same_keys):
        raise ClassUnsupported(node, 'set.' + name + ' over a union of sets needs per-alternative tables', types=(('receiver', shape(receiver)),), proof='set difference operand protocol')
    if name == 'difference' and arguments and plans[0] is None:
        raise ClassUnsupported(node, 'set.difference with several operands starting with a set needs set_difference followed by updates; iterable first operands and difference_update are implemented', proof='set difference operand protocol')
    record = None
    if name == 'difference':
        record = model.mappings.record(plan, node, 'set', 'difference_copy')
        for kind in receivers:model.mappings.contribute_key(record, kind.record.key, node)
    _sites(model)[(plan.index, id(node))] = (name, record, plans)
    return model.cell(plan, node, record.kind if record is not None else 'none')


def _analyze_disjoint(model, plan, node, receiver, arguments, keywords, environment):
    """set_isdisjoint with a non-set argument: iterate it, stop at the first member."""
    from .native_set_algebra import _set_kinds
    from .native_classes import ClassUnsupported, Cell, shape
    receivers = _set_kinds(receiver, frozen=True)
    if receivers is None or keywords or len(arguments) != 1 or isinstance(node.args[0], ast.Starred):return None
    if arguments[0].root().tag is None and not model.final:return model.cell(plan, node)
    if _set_kinds(arguments[0], frozen=True) is not None:return None
    if len(receivers) != 1:
        raise ClassUnsupported(node, 'set.isdisjoint over a union of sets needs per-alternative tables', types=(('receiver', shape(receiver)),), proof='set isdisjoint operand protocol')
    source = model.iterators.source(plan, node, arguments[0], ('set_isdisjoint', 0), environment=environment)
    model.iterators.demand(plan, node, Cell(source), environment)
    _sites(model)[(plan.index, id(node))] = ('isdisjoint', None, [source])
    return model.cell(plan, node, 'bool')


def _analyze_union(model, plan, node, receiver, arguments, keywords, environment):
    """set.union(*others): copy the receiver, then add every item of each operand in order."""
    from .native_set_algebra import _set_kinds
    from .native_classes import ClassUnsupported, Cell, shape
    receivers = _set_kinds(receiver, frozen=False)
    if receivers is None or keywords or any(isinstance(argument, ast.Starred) for argument in node.args):return None
    if any(argument.root().tag is None for argument in arguments) and not model.final:return model.cell(plan, node)
    plans = [None if _set_kinds(argument, frozen=True) is not None else 'iterable' for argument in arguments]
    if all(item is None for item in plans) and len(arguments) == 1:return None
    if len(receivers) != 1:
        raise ClassUnsupported(node, 'set.union over a union of sets needs per-alternative tables', types=(('receiver', shape(receiver)),), proof='set union operand protocol')
    record = model.mappings.record(plan, node, 'set', 'union_copy')
    model.mappings.contribute_key(record, receivers[0].record.key, node)
    for index, argument in enumerate(arguments):
        if plans[index] is None:
            for kind in _set_kinds(argument, frozen=True):model.mappings.contribute_key(record, kind.record.key, node)
            continue
        source = model.iterators.source(plan, node, argument, ('set_union', index), environment=environment)
        model.mappings.contribute_key(record, model.iterators.demand(plan, node, Cell(source), environment), node)
        plans[index] = source
    _sites(model)[(plan.index, id(node))] = ('union', record, plans)
    return model.cell(plan, node, record.kind)


def _emit_union(emitter, node, record, plans):
    from .native_classes import Expression
    sets = emitter.model.mappings.cpython_sets
    before, receiver = emitter.capture(emitter.expression(node.func.value))
    values = []
    for argument in node.args:
        more, value = emitter.capture(emitter.expression(argument))
        before += more
        values.append(value)
    record.emitted = True
    target = Expression(emitter.fresh(), record.kind)
    code = 'let ' + target.code + '=' + sets.new(emitter, record) + ';' + sets.merge(emitter, node, target, receiver)
    for value, source in zip(values, plans):
        if source is None:
            code += sets.merge(emitter, node, target, value)
            continue
        cursor = emitter.model.iterators.construct(emitter, node, value, kind=source)
        setup, cursor = emitter.capture(cursor)
        pulled = emitter.model.iterators.pull(emitter, node, cursor)
        item = emitter.fresh()
        code += '{' + setup + 'while let Some(' + item + ')=(' + pulled.code + '){' + sets.insert(emitter, node, target, Expression(item, pulled.kind)) + '}}'
    wanted = emitter.kind(node)
    return Expression('{' + before + code + emitter.coerce(Expression(target.code, record.kind), wanted, node) + '}', wanted)


def _emit_disjoint(emitter, node, source):
    from .native_classes import Expression
    before, receiver = emitter.capture(emitter.expression(node.func.value))
    more, value = emitter.capture(emitter.expression(node.args[0]))
    target = Expression(emitter.fresh(), receiver.kind)
    cursor = emitter.model.iterators.construct(emitter, node, value, kind=source)
    setup, cursor = emitter.capture(cursor)
    pulled = emitter.model.iterators.pull(emitter, node, cursor)
    item, found = emitter.fresh(), emitter.fresh()
    from .native_unions import project
    # The membership test raises CPython's unhashable-key TypeError.
    member = project(pulled.kind, item, lambda kind, code: emitter.model.mappings.comparison(
        emitter, ast.In(), Expression('(' + code + ').clone()', kind), target, node))
    code = (before + more + 'let ' + target.code + '=(' + receiver.code + ').clone();' + setup + 'let mut ' + found + '=false;'
            'while let Some(' + item + ')=(' + pulled.code + '){if ' + member + '{' + found + '=true;break;}}')
    wanted = emitter.kind(node)
    return Expression('{' + code + emitter.coerce(Expression('!' + found, 'bool'), wanted, node) + '}', wanted)


def emit(emitter, node):
    from .native_classes import Expression, shape
    from .native_set_algebra import _inplace
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site is None:return None
    name, record, plans = site
    if name == 'isdisjoint':return _emit_disjoint(emitter, node, plans[0])
    if name == 'union':return _emit_union(emitter, node, record, plans)
    sets = emitter.model.mappings.cpython_sets
    before, receiver = emitter.capture(emitter.expression(node.func.value))
    values = []
    for argument in node.args:
        more, value = emitter.capture(emitter.expression(argument))
        before += more
        values.append(value)
    if name == 'difference':
        record.emitted = True
        target = Expression(emitter.fresh(), record.kind)
        from .native_unions import project
        # Every receiver alternative has the same key layout, so each copy has the result's table type.
        copied = project(receiver.kind, receiver.code, lambda kind, code: emitter.at('(' + code + ').borrow().copy_set()', node))
        code = ('let ' + target.code + '=Rc::new(RefCell::new(' + copied + '));')
    else:
        target = Expression(emitter.fresh(), receiver.kind)
        code = 'let ' + target.code + '=(' + receiver.code + ').clone();'
    for value, source in zip(values, plans):
        if source is None:
            code += '{' + _inplace(emitter, ast.Sub(), target, value, node).code + ';}'
            continue
        cursor = emitter.model.iterators.construct(emitter, node, value, kind=source)
        setup, cursor = emitter.capture(cursor)
        pulled = emitter.model.iterators.pull(emitter, node, cursor)
        item = emitter.fresh()
        discard = sets.query(emitter, node, target, Expression(item + '.clone()', pulled.kind), remove=True)
        code += ('{' + setup + 'while let Some(' + item + ')=(' + pulled.code + '){let _=' + discard + ';}'
                 + emitter.at(target.code + '.borrow_mut().compact_after_discards()', node) + ';}')
    result = target.code if name == 'difference' else '()'
    wanted = emitter.kind(node)
    return Expression('{' + before + code + emitter.coerce(Expression(result, record.kind if record is not None else 'none'), wanted, node) + '}', wanted)
