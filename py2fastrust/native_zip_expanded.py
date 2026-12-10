"""zip(*iterables) with a runtime number of argument iterators.

Like zip_new/zip_next in CPython, iter() is taken for every argument when
zip() is called, and each pull advances the iterators in order until one is
exhausted. Strict pulls check the rest of the arguments for length mismatches
when the first source stops. Items are variable-length tuples.
"""


SOURCE_IDENTITY = ("zip_expanded", 0)


def analyze(model, plan, node, site, environment):
    from .native_classes import Cell
    from .native_iterator_hints import ABSENT
    from .native_source_lengths import analyze_truth
    registry = model.iterators
    record = registry._record(plan, node, 'zip_expanded')
    record.hint_protocol = ABSENT
    record.adapter = ZipExpanded
    record.checked_length = bool(site.keywords)
    for _, flag in site.keywords:
        analyze_truth(model, plan, node, flag, environment)
    record.input_types = (registry.source(plan, node, site.element, SOURCE_IDENTITY, environment=environment,
                                          protocol_identity=SOURCE_IDENTITY),)
    registry._contribute(record.element, Cell('tuple_sequence', (registry.item(record.input_types[0]),)), node)
    return record


def emit(emitter, node, record, vector, element, keywords):
    from .native_classes import Expression
    record.emitted = True
    emitter.model.materialized_tuple = True
    registry = emitter.model.iterators
    sources, item = emitter.fresh(), emitter.fresh()
    constructed = registry.construct(emitter, node, Expression(item, element), kind=record.input_types[0],
                                     protocol_identity=SOURCE_IDENTITY)
    setup = fields = ''
    if record.checked_length:
        strict = emitter.fresh()
        setup = f'let {strict}={emitter.truth(keywords["strict"], node)};'
        fields = f',strict:{strict}'
    code = ('{' + setup + 'let mut ' + sources + '=Vec::with_capacity(' + vector + '.len());for '
            + item + ' in ' + vector + '{let ' + item + '=' + constructed.code + ';'
            + sources + '.push(' + item + ');}'
            + 'Rc::new(RefCell::new(ClassIteratorState_' + str(record.index)
            + '{sources:' + sources + fields + '}))}')
    return Expression(code, record.kind)


class ZipExpanded:
    @staticmethod
    def owned(record):
        return tuple(record.input_types)

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        from .native_classes import Cell
        registry.demand(plan, node, Cell(record.input_types[0]), environment, active + (record.index,))
        return record.element

    @staticmethod
    def may_call(registry, record, seen):
        return registry.may_call(record.input_types[0], seen | {record.index})

    @staticmethod
    def fields(emitter, record):
        strict = ',strict:bool' if record.checked_length else ''
        return 'sources:Vec<' + emitter.rust_type(record.input_types[0]) + '>' + strict

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_classes import Expression, shape
        record = value.kind.record
        source_kind = record.input_types[0]
        kind = shape(record.element)
        active += (record.index,)
        count, values, position, source, current, label = (emitter.fresh() for _ in range(6))
        source_item = Expression(source, source_kind)
        source_list = value.code + '.borrow().sources'
        capture_source = f'let {source}={source_list}[{position}].clone();'
        setup = check = ''
        if record.checked_length:
            strict = emitter.fresh()
            setup = f'let {strict}={value.code}.borrow().strict;'
            nested = registry.pull(emitter, node, source_item, active, stop='propagate', clear_stop_if=strict)
            probe = registry.pull(emitter, node, source_item, active, stop='clear')
            shorter = _length_error(emitter, node, position, 'shorter')
            longer = _length_error(emitter, node, position, 'longer')
            check = (f'if {strict}{{if {position}!=0{{{shorter};}}'
                     f'for {position} in 1..{count}{{{capture_source}'
                     f'if ({probe.code}).is_some(){{{longer};}}}}}}')
        else:
            nested = registry.pull(emitter, node, source_item, active, stop='propagate')
        code = (f"'{label}:{{let {count}={source_list}.len();if {count}==0{{break '{label} None;}}"
                + setup + f'let mut {values}=Vec::with_capacity({count});for {position} in 0..{count}{{'
                + capture_source + f'let Some({current})=({nested.code})else{{{check}'
                + f"break '{label} None;}};{values}.push({current});}}Some(NativeTuple::from_vec({values}))}}")
        return Expression(code, kind)


def _length_error(emitter, node, position, relation):
    message = (f'if {position}==1{{format!("ValueError: zip() argument {{}} is {relation} than argument 1",{position}+1)}}'
               f'else{{format!("ValueError: zip() argument {{}} is {relation} than arguments 1-{{}}",{position}+1,{position})}}')
    return emitter.at(f'Err::<(),String>({message})', node)
