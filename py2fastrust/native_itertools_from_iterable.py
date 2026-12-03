"""``itertools.chain.from_iterable(iterable)`` as a lazy flattening iterator.

Following chain_new_from_iterable and chain_next in Modules/itertoolsmodule.c
(3.14): the outer iterator is created at the call, each inner iterable is
turned into an iterator only when the previous one is exhausted, and the
outer source is dropped once it is exhausted.
"""
import ast


def _receiver(model, plan, node, environment):
    from .native_module_calls import BuiltinRef
    function = node.func
    if not (isinstance(function, ast.Attribute) and function.attr == 'from_iterable'):return False
    value = model.expression(plan, function.value, environment).root()
    return value.tag == 'function' and value.args == (BuiltinRef('itertools', 'chain'),)


def analyze(model, plan, node, environment):
    from .native_classes import ClassUnsupported
    if not _receiver(model, plan, node, environment):return None
    if node.keywords or len(node.args) != 1 or isinstance(node.args[0], ast.Starred):
        raise ClassUnsupported(node, 'chain.from_iterable() takes exactly one positional iterable; other bindings are not implemented',
                               proof='chain.from_iterable argument binding')
    registry = model.iterators
    source = model.expression(plan, node.args[0], environment)
    record = registry._record(plan, node, 'itertools_from_iterable')
    from .native_iterator_hints import ABSENT
    record.hint_protocol = ABSENT
    record.adapter = FromIterableState
    record.tool = 'from_iterable'
    record.input_values = (source,)
    outer = registry.source(plan, node, source, ('itertools', 'from_iterable', 0), environment=environment)
    inner = registry.source(plan, node, registry.item(outer), ('itertools', 'from_iterable', 1), environment=environment)
    record.input_types = (outer, inner)
    registry._contribute(record.element, registry.item(inner), node)
    sites = model.__dict__.setdefault('chain_from_iterable_sites', {})
    sites[(plan.index, id(node))] = record
    return model.cell(plan, node, record.kind)


def emit(emitter, node):
    from .native_classes import Expression, shape
    record = getattr(emitter.model, 'chain_from_iterable_sites', {}).get((emitter.plan.index, id(node)))
    if record is None:return None
    record.emitted = True
    from .native_finite_cursors import mark_emitted
    for source in record.input_types:mark_emitted(emitter.model.iterators, source)
    setup, source = emitter.capture(emitter.expression(node.args[0]))
    cursor = emitter.model.iterators.construct(emitter, node, source, kind=record.input_types[0])
    return Expression('{' + setup + f'Rc::new(RefCell::new(ClassIteratorState_{record.index}{{source:Some({cursor.code}),active:None}}))}}', record.kind)


class FromIterableState:
    @staticmethod
    def owned(record):
        from .native_classes import shape
        return (*record.input_types, *(shape(value)for value in record.input_values))

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        from .native_classes import Cell
        for source in record.input_types:
            registry.demand(plan, node, Cell(source), environment, active + (record.index,))
        return record.element

    @staticmethod
    def may_call(registry, record, seen):
        return any(registry.may_call(source, seen | {record.index})for source in record.input_types)

    @staticmethod
    def fields(emitter, record):
        outer, inner = record.input_types
        return f'source:Option<{emitter.rust_type(outer)}>,active:Option<{emitter.rust_type(inner)}>'

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_classes import Expression, shape
        record = value.kind.record
        kind = shape(record.element)
        outer, inner = record.input_types
        label = 'from_iterable_pull_' + emitter.fresh()
        cursor, source, item, raw = emitter.fresh(), emitter.fresh(), emitter.fresh(), emitter.fresh()
        nested = registry.pull(emitter, node, Expression(source, outer), active + (record.index,), stop='clear')
        constructed = registry.construct(emitter, node, Expression(raw, shape(registry.item(outer))), kind=inner)
        pulled = registry.pull(emitter, node, Expression(cursor, inner), active + (record.index,), stop='clear')
        converted = emitter.coerce(Expression(item, pulled.kind), kind, node)
        code = ("'" + label + ':loop{'
                'let ' + cursor + '={' + value.code + '.borrow().active.clone()};'
                'let ' + cursor + '=if let Some(cursor)=' + cursor + '{cursor}else{'
                'let Some(' + source + ')=({' + value.code + '.borrow().source.clone()})else{break \'' + label + ' None;};'
                'let Some(' + raw + ')=(' + nested.code + ')else{' + value.code + '.borrow_mut().source=None;break \'' + label + ' None;};'
                'let cursor=' + constructed.code + ';' + value.code + '.borrow_mut().active=Some(cursor.clone());cursor};'
                'if let Some(' + item + ')=' + pulled.code + '{break \'' + label + ' Some(' + converted + ');}'
                + value.code + '.borrow_mut().active=None;}')
        return Expression('{' + code + '}', kind)
