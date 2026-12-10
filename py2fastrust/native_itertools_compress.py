"""The two original typed cursors used by CPython's itertools.compress."""
from .native_types import EmptyType, alternatives


def bind(positional, keywords):
    roles = ('data', 'selectors')
    keywords = dict(keywords)
    total = len(positional) + len(keywords)
    if total > 2:
        category = 'arguments' if positional else 'keyword arguments'
        return None, f'TypeError: compress() takes at most 2 {category} ({total} given)'
    values = list(positional)
    for index, role in enumerate(roles[len(values):], start=len(values)):
        if role not in keywords:
            return None, f'TypeError: compress() missing required argument {role!r} (pos {index + 1})'
        values.append(keywords[role])
    return values, None


def analyze(model, plan, node, positional, keywords, environment, *, factory):
    from .native_itertools import ToolCall
    from .native_iterator_hints import ABSENT

    sources, error = bind(positional, keywords)
    if error is not None:
        return ToolCall(factory('none'), error=error)
    registry = model.iterators
    record = registry._record(plan, node, 'itertools_compress')
    record.adapter = CompressState
    record.hint_protocol = ABSENT
    record.tool = 'compress'
    record.input_types = tuple(registry.source(plan, node, source, ('itertools', 'compress', index), environment=environment)
                               for index, source in enumerate(sources))
    registry._contribute(record.element, registry.item(record.input_types[0]), node)
    return ToolCall(factory(record.kind), record)


def emit(emitter, node, call, positional, keywords):
    from .native_classes import Expression

    values, error = bind(positional, keywords)
    assert error is None
    record = call.iterator
    record.emitted = True
    registry = emitter.model.iterators
    setup = ''
    fields = []
    for role, value, kind in zip(('data', 'selectors'), values, record.input_types):
        before, cursor = emitter.capture(registry.construct(emitter, node, value, kind=kind))
        setup += before
        fields.append(f'{role}:{cursor.code}')
    code = f'Rc::new(RefCell::new(ClassIteratorState_{record.index}{{' + ','.join(fields) + '}))'
    return Expression('{' + setup + code + '}', record.kind)


class CompressState:
    @staticmethod
    def owned(record):
        return record.input_types

    @staticmethod
    def may_call(registry, record, seen):
        from .native_classes import InstanceType, shape

        mask = shape(registry.item(record.input_types[1]))
        return (any(isinstance(kind, InstanceType) for kind in alternatives(mask))
                or any(registry.may_call(source, seen | {record.index}) for source in record.input_types))

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        from .native_classes import Cell, Environment, shape
        from .native_source_lengths import analyze_truth

        active = active + (record.index,)
        data = registry.demand(plan, node, Cell(record.input_types[0]), environment, active)
        registry._contribute(record.element, data, node)
        after_data = Environment(environment)
        selector = registry.demand(plan, node, Cell(record.input_types[1]), after_data, active)
        if not isinstance(shape(data), EmptyType):
            if not isinstance(shape(selector), EmptyType):
                analyze_truth(registry.model, plan, node, selector, after_data, identity=('compress_truth', record.index))
            joined = registry.model.join(environment, after_data, node, 'compress_selector')
            registry.model.replace_environment(environment, joined)
        return record.element

    @staticmethod
    def fields(emitter, record):
        data, selectors = map(emitter.rust_type, record.input_types)
        return f'data:{data},selectors:{selectors}'

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_classes import Expression, shape

        record = value.kind.record
        kind = shape(record.element)
        active = active + (record.index,)
        data, selectors, item, mask = (emitter.fresh() for _ in range(4))
        code = (f'{{let ({data},{selectors})={{let state={value.code}.borrow();'
                '(state.data.clone(),state.selectors.clone())};loop{')
        pulled = registry.pull(emitter, node, Expression(data, record.input_types[0]), active)
        code += f'let Some({item})=({pulled.code})else{{break None;}};'
        if isinstance(pulled.kind, EmptyType):
            return Expression(code + f'match {item}{{}}' + '}}', kind)
        selected = registry.pull(emitter, node, Expression(selectors, record.input_types[1]), active)
        code += f'let Some({mask})=({selected.code})else{{break None;}};'
        if isinstance(selected.kind, EmptyType):
            return Expression(code + f'match {mask}{{}}' + '}}', kind)
        truth = emitter.truth(Expression(mask, selected.kind), node, identity=('compress_truth', record.index))
        converted = emitter.coerce(Expression(item, pulled.kind), kind, node)
        return Expression(code + f'if {truth}{{break Some({converted});}}' + '}}', kind)
