"""The CPython reversed sequence protocol for retained source instances."""
from .call_semantics import Argument, CallArguments


def analyze(model, plan, node, value, environment):
    from .native_classes import Cell, shape
    from .native_source_lengths import analyze_slot, member

    kind = shape(value)
    item = member(model, kind, ('__getitem__',), node)
    if item is None:
        return None
    length = analyze_slot(model, plan, node, value, environment, '__len__', identity='reversed_sequence')
    if length is None:
        return None
    record = model.iterators._record(plan, node, 'source_reverse_sequence', kind)
    record.adapter = ReverseSequence
    record.hint_protocol = ReverseSequence
    record.instance_kind = kind
    record.item_member = item
    return Cell(record.kind)


def construct(emitter, node, value, record):
    from .native_classes import Expression
    from .native_source_lengths import emit_length_size

    before, owner = emitter.capture(value)
    remaining = emitter.fresh()
    length = emit_length_size(emitter, node, owner, identity='reversed_sequence')
    record.emitted = True
    state = f'ClassIteratorState_{record.index}{{source:Some({owner.code}),remaining:{remaining}}}'
    return Expression('{' + before + f'let {remaining}={length};Rc::new(RefCell::new({state}))' + '}', record.kind)


class ReverseSequence:
    @staticmethod
    def owned(record):
        return (record.instance_kind,)

    @staticmethod
    def may_call(registry, record, seen):
        return True

    @staticmethod
    def fields(emitter, record):
        return 'source:Option<' + emitter.rust_type(record.instance_kind) + '>,remaining:usize'

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        from .native_aot_callables import analyze_values
        from .native_classes import Cell

        model = registry.model
        namespace = model.class_namespaces
        member = record.item_member
        namespace.observe_method(member, node)
        site = analyze_values(
            model.callable_cells, plan, node, member.function_cell,
            CallArguments((Argument(node), Argument(node)), ()),
            [model.cell_for_kind(record.instance_kind), Cell('int')], [], environment,
            identity=('source_reverse_getitem', record.index),
        )
        record.demands[plan.index, id(node)] = site
        registry._contribute(record.element, site.result, node)
        return record.element

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_aot_callables import emit_values
        from .native_class_binding_contexts import CapturedClassContext
        from .native_class_calls import body_synchronous
        from .native_class_iterators import demand_key
        from .native_classes import ClassUnsupported, Expression, shape
        from .native_module_linking import ClassReferenceType
        from .native_source_lengths import _suppressed

        record = value.kind.record
        site = record.demands.get(demand_key(emitter, node))
        if site is None:
            raise ClassUnsupported(node, 'reversed source sequence has no registered __getitem__ pull at this consumer',
                                   proof='source reverse item callback effects')
        kind = shape(record.element)
        member = record.item_member
        owner, state, remaining, source, class_ref, outcome = (emitter.fresh() for _ in range(6))
        context = Expression(class_ref, ClassReferenceType(registry.model.classes[record.instance_kind.name].index))
        before, function = emitter.capture(registry.model.class_namespaces.emit_get(emitter, node, context, member))
        result = emit_values(
            emitter, node, site, function,
            [Expression(source + '.clone()', record.instance_kind), Expression(f'class_from_usize({remaining}-1)', 'int')],
            [], kind, captured_class_context=CapturedClassContext(member, context),
        )
        flow = 'ClassResult<' + emitter.rust_type(kind) + '>'
        call = before + 'Ok(' + result.code + ')'
        call = '(||->' + flow + '{' + call + '})()' if body_synchronous(registry.model, emitter.plan) else '(async{' + call + '}).await'
        stopped = _suppressed(registry.model, ('IndexError', 'StopIteration'))
        # Release the cursor borrow across the source callback. A failed pull
        # exhausts the cursor even when the exception must propagate.
        code = (f'{{let {owner}=&({value.code});let ({remaining},{source})='
                f'{{let {state}={owner}.borrow();({state}.remaining,{state}.source.clone())}};'
                f'if {remaining}==0{{{owner}.borrow_mut().source=None;None}}else{{'
                f'let {source}={source}.expect("active reverse cursor has a source");'
                f'let {class_ref}={{{source}.borrow().class_definition.clone()}};'
                f'let {outcome}:{flow}={call};match {outcome}{{'
                f'Ok(value)=>{{{owner}.borrow_mut().remaining={remaining}-1;Some(value)}},'
                f'Err(error)=>{{{{let mut {state}={owner}.borrow_mut();{state}.remaining=0;{state}.source=None;}}'
                f'if {stopped}{{None}}else{{return Err(error);}}}}}}}}}}')
        return Expression(code, kind)

    @staticmethod
    def dictionary_sources(record):
        return ()

    @staticmethod
    def analyze_hint(model, plan, node, record, environment):
        from .native_source_lengths import analyze_slot

        analyze_slot(model, plan, node, model.cell_for_kind(record.instance_kind), environment,
                     '__len__', identity=('reverse_sequence_hint', record.index))

    @staticmethod
    def emit(emitter, node, value):
        from .native_classes import Expression
        from .native_source_lengths import emit_hint

        record = value.kind.record
        cursor, state, remaining, owner, length = (emitter.fresh() for _ in range(5))
        # CPython's hint is zero if the live owner has shrunk below the current
        # index. Exhausted cursors do not call __len__ again.
        def measure(size):
            return f'{{let {length}={size};if {length}<{remaining}{{0_usize}}else{{{remaining}}}}}'
        hint = emit_hint(emitter, node, Expression(owner, record.instance_kind), None,
                         identity=('reverse_sequence_hint', record.index), measure=measure)
        return (f'{{let {cursor}=&({value.code});let ({remaining},{owner})='
                f'{{let {state}={cursor}.borrow();({state}.remaining,{state}.source.clone())}};'
                f'if {remaining}==0{{0_usize}}else{{'
                f'let {owner}={owner}.expect("active reverse cursor has a source");'
                f'{hint}}}}}')
