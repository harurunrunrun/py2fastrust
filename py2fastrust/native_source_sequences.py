"""Forward sequence iteration over a retained source __getitem__ binding."""


def has_protocol(model, kind):
    from .native_instance_calls import defines_slot
    return defines_slot(model, kind, '__getitem__')


def analyze(registry, plan, node, value, identity):
    from .native_classes import shape
    from .native_iterator_hints import ABSENT
    kind = shape(value)
    if not has_protocol(registry.model, kind):
        return None
    from .native_source_lengths import member
    from .native_instance_calls import defines_slot
    member(registry.model, kind, ('__getitem__',), node)
    record = registry._record(plan, node, 'source_sequence', (kind, identity))
    record.adapter = SourceSequenceState
    record.instance_kind = kind
    record.hint_protocol = SequenceHint if defines_slot(registry.model, kind, '__len__') else ABSENT
    return record.kind


def construct(registry, emitter, node, source, identity):
    from .native_classes import ClassUnsupported, Expression
    if not has_protocol(registry.model, source.kind):
        return None
    record = registry.sites.get((emitter.plan.index, id(node), 'source_sequence', (source.kind, identity)))
    if record is None:
        raise ClassUnsupported(node, 'source sequence iteration has no matching analyzed cursor construction',
                               proof='source __getitem__ iteration ownership')
    record.emitted = True
    return Expression(f'Rc::new(RefCell::new(ClassIteratorState_{record.index}{{source:Some({source.code}),index:0}}))',
                      record.kind)


class SourceSequenceState:
    @staticmethod
    def owned(record):
        return (record.instance_kind,)

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        from .native_classes import Environment
        from .native_source_lengths import analyze_slot
        model = registry.model
        inside = Environment(environment)
        value = model.cell_for_kind(record.instance_kind)
        index = model.cell_for_kind('int')
        site = analyze_slot(model, plan, node, value, inside, '__getitem__',
                            ('sequence_iterator', record.index), arguments=(index,))
        record.demands[(plan.index, id(node))] = site
        registry._contribute(record.element, site.callback.result, node)
        model.replace_environment(environment, model.join(environment, inside, node, 'sequence_iterator_pull'))
        return record.element

    @staticmethod
    def may_call(registry, record, seen):
        return True

    @staticmethod
    def fields(emitter, record):
        return 'source:Option<' + emitter.rust_type(record.instance_kind) + '>,index:usize'

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_classes import ClassUnsupported, Expression, shape
        from .native_class_calls import body_synchronous
        from .native_class_iterators import demand_key
        from .native_source_lengths import _suppressed, emit_slot
        record = value.kind.record
        site = record.demands.get(demand_key(emitter, node))
        if site is None:
            raise ClassUnsupported(node, 'source sequence iteration has no analyzed __getitem__ call for this pull',
                                   proof='source __getitem__ pull callback effects')
        owner, index, state, item, outcome = (emitter.fresh() for _ in range(5))
        kind = shape(record.element)
        position = Expression(f'class_from_usize({index})', 'int')
        before, result = emit_slot(emitter, node, Expression(owner, record.instance_kind), site,
                                   arguments=(position,))
        flow = f'ClassResult<{emitter.rust_type(kind)}>'
        body = before + 'Ok(' + emitter.coerce(result, kind, node) + ')'
        call = f'(||->{flow}{{{body}}})()' if body_synchronous(emitter.model, emitter.plan) else f'(async{{{body}}}).await'
        exhausted = _suppressed(emitter.model, ('IndexError', 'StopIteration'))
        overflow = emitter.at('Err::<(),String>("OverflowError: iter index too large".to_owned())', node)
        code = (
            f'{{let ({owner},{index})={{let {state}={value.code}.borrow();({state}.source.clone(),{state}.index)}};'
            f'match {owner}{{None=>None,Some({owner})=>{{if {index}==isize::MAX as usize{{{overflow};}}'
            f'let {outcome}:{flow}={call};match {outcome}{{Ok({item})=>{{{value.code}.borrow_mut().index+=1;Some({item})}},'
            f'Err(error) if {exhausted}=>{{{value.code}.borrow_mut().source.take();None}},Err(error)=>return Err(error)}}}}}}}}'
        )
        return Expression(code, kind)


class SequenceHint:
    @staticmethod
    def dictionary_sources(record):
        return ()

    @staticmethod
    def analyze_hint(model, plan, node, record, environment):
        from .native_classes import Environment
        from .native_source_lengths import analyze_length
        inside = Environment(environment)
        size = analyze_length(model, plan, node, model.cell_for_kind(record.instance_kind), inside,
                              identity=('sequence_cursor_length_hint', record.index))
        model.replace_environment(environment, model.join(environment, inside, node, 'source_sequence_length_hint'))
        return size

    @staticmethod
    def emit(emitter, node, value):
        from .native_classes import Expression
        from .native_source_lengths import emit_hint
        record = value.kind.record
        handle, owner = emitter.fresh(), emitter.fresh()
        length = emit_hint(emitter, node, Expression(owner, record.instance_kind), None,
                           identity=('sequence_cursor_length_hint', record.index),
                           measure=lambda size: f'({size}).saturating_sub({handle}.borrow().index)')
        return (f'{{let {handle}=&({value.code});let {owner}={{{handle}.borrow().source.clone()}};'
                f'match {owner}{{None=>0,Some({owner})=>{length}}}}}')
