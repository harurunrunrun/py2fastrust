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
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ('difference', 'difference_update')):return None
    name = node.func.attr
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
    if len(receivers) != 1:
        raise ClassUnsupported(node, 'set.' + name + ' over a union of sets needs per-alternative tables', types=(('receiver', shape(receiver)),), proof='set difference operand protocol')
    if name == 'difference' and arguments and plans[0] is None:
        raise ClassUnsupported(node, 'set.difference with several operands starting with a set needs set_difference followed by updates; iterable first operands and difference_update are implemented', proof='set difference operand protocol')
    record = None
    if name == 'difference':
        record = model.mappings.record(plan, node, 'set', 'difference_copy')
        model.mappings.contribute_key(record, receivers[0].record.key, node)
    _sites(model)[(plan.index, id(node))] = (name, record, plans)
    return model.cell(plan, node, record.kind if record is not None else 'none')


def emit(emitter, node):
    from .native_classes import Expression, shape
    from .native_set_algebra import _inplace
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site is None:return None
    name, record, plans = site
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
        code = ('let ' + target.code + '=Rc::new(RefCell::new(' + emitter.at('(' + receiver.code + ').borrow().copy_set()', node) + '));')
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
