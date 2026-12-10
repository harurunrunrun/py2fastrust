"""Replay one typed source cursor independently in multiple tee branches."""
from .native_types import EMPTY, TupleSequenceType, alternatives


def _tee(kind):
    from .native_class_iterators import iterator_kind

    return iterator_kind(kind) and kind.record.operation == 'itertools_tee'


def analyze(model, plan, node, positional, keywords, environment, *, factory):
    from .native_classes import ClassUnsupported, InstanceType, shape
    from .native_guard_flow import AnalysisPending
    from .native_iterator_hints import ABSENT
    from .native_itertools import ToolCall
    from .native_itertools_batched import INDEX_KINDS

    count = len(positional)
    if keywords:
        return ToolCall(factory('none'), error='TypeError: itertools.tee() takes no keyword arguments')
    if count == 0:
        return ToolCall(factory('none'), error='TypeError: tee expected at least 1 argument, got 0')
    if count > 2:
        return ToolCall(factory('none'), error=f'TypeError: tee expected at most 2 arguments, got {count}')

    rank = shape(positional[1]) if count == 2 else 'int'
    source = shape(positional[0])
    if (rank is None or source is None) and not model.final:
        raise AnalysisPending()
    if any(isinstance(kind, InstanceType) for kind in alternatives(rank)):
        raise ClassUnsupported(node, 'itertools.tee needs a source __index__ callback for this branch count',
                               types=(('n', rank),), proof='tee signed-size argument')

    model.materialized_tuple = True
    if not any(kind in INDEX_KINDS for kind in alternatives(rank)):
        return ToolCall(factory(TupleSequenceType(EMPTY)))

    registry = model.iterators
    if _tee(source):
        return ToolCall(factory(TupleSequenceType(source)), source.record)
    if any(_tee(kind) for kind in alternatives(source)):
        raise ClassUnsupported(node, 'itertools.tee needs a proved source branch to flatten existing tee iterators',
                               types=(('iterable', source),), proof='tee shared data source identity')
    from .native_class_iterators import default_noniterable
    if any(isinstance(kind, InstanceType) and not default_noniterable(model, kind) for kind in alternatives(source)):
        raise ClassUnsupported(node, 'itertools.tee needs a second __iter__ lookup on custom iterators and flattening of any returned tee',
                               types=(('iterable', source),), proof='tee source iteration protocol')

    record = registry._record(plan, node, 'itertools_tee')
    record.adapter = TeeState
    record.tool = '_tee'
    record.hint_protocol = ABSENT
    record.input_type = registry.source(plan, node, positional[0], ('tee', record.index), environment=environment)
    registry._contribute(record.element, registry.item(record.input_type), node)
    return ToolCall(factory(TupleSequenceType(record.kind)), record)


def emit(emitter, node, call, positional):
    from .native_classes import Expression, shape
    from .native_itertools_batched import _size as ssize

    wanted = shape(call.result)
    size = '2isize' if len(positional) == 1 else ssize(emitter, node, positional[1])
    record = call.iterator
    if record is None:
        return Expression('{let _=' + size + ';unreachable!("invalid tee branch count")}', wanted)
    record.emitted = True
    rank, count, branches, buffer, position = (emitter.fresh() for _ in range(5))
    invalid = emitter.at('Err::<(),String>("ValueError: n must be >= 0".to_owned())', node)
    check = (f'if {count}>(isize::MAX as usize)/std::mem::size_of::<usize>()-3{{Err("MemoryError".to_owned())}}'
             f'else{{{branches}.try_reserve_exact({count}).map_err(|_|"MemoryError".to_owned())}}')
    reserve = emitter.at(check, node)
    allocation = (f'let {rank}={size};if {rank}<0{{{invalid};}}let {count}={rank} as usize;'
                  f'let mut {branches}=Vec::new();{reserve};')
    if _tee(positional[0].kind):
        bind = (f'let ({buffer},{position})={{let state=({positional[0].code}).borrow();'
                '(state.branch.buffer.clone(),state.branch.position)};')
    else:
        cursor = emitter.model.iterators.construct(emitter, node, positional[0], kind=record.input_type)
        bind = f'let {position}=0usize;let {buffer}=Rc::new(RefCell::new(NativeTeeBuffer::new({cursor.code})));'
    fill = (bind + f'{buffer}.borrow_mut().attach({position},{count});'
            f'for _ in 0..{count}{{{branches}.push(Rc::new(RefCell::new(ClassIteratorState_{record.index}'
            f'{{branch:NativeTeeBranch{{buffer:{buffer}.clone(),position:{position}}}}})));}}')
    return Expression('{' + allocation + f'if {count}>0{{{fill}}}NativeTuple::from_vec({branches})' + '}', wanted)


class TeeState:
    @staticmethod
    def owned(record):
        from .native_classes import shape

        return (record.input_type, shape(record.element))

    @staticmethod
    def may_call(registry, record, seen):
        return registry.may_call(record.input_type, seen | {record.index})

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        from .native_classes import Cell, Environment

        inside = Environment(environment)
        item = registry.demand(plan, node, Cell(record.input_type), inside, active + (record.index,))
        registry._contribute(record.element, item, node)
        if TeeState.may_call(registry, record, frozenset()):
            record.demands[plan.index, id(node)] = True
            model = registry.model
            model.replace_environment(environment, model.join(environment, inside, node, 'tee_pull'))
        return record.element

    @staticmethod
    def fields(emitter, record):
        from .native_classes import shape

        return f'branch:NativeTeeBranch<{emitter.rust_type(record.input_type)},{emitter.rust_type(shape(record.element))}>'

    @staticmethod
    def show(emitter, value, node, representation):
        return 'format!("<itertools._tee object at 0x{:x}>",Rc::as_ptr(&(' + value.code + '))as usize)'

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_classes import Expression, shape
        from .native_iterator_stop_policy import result
        from .native_statement_lifetimes import unbraced_expression

        record = value.kind.record
        wanted = shape(record.element)
        buffer, source, position, item, pulled = (emitter.fresh() for _ in range(5))
        label = 'tee_pull_' + emitter.fresh()
        owner = value.code
        source_item = registry.pull(emitter, node, Expression(source, record.input_type), active + (record.index,), stop='clear')
        attempt = result(emitter, Expression(unbraced_expression(source_item.code), source_item.kind))
        reentry = emitter.at('Err::<(),String>("RuntimeError: cannot re-enter the tee iterator".to_owned())', node)
        stored = emitter.coerce(Expression(item, source_item.kind), wanted, node)
        code = (f"'{label}:{{let ({buffer},{position})={{let state={owner}.borrow();"
                f'(state.branch.buffer.clone(),state.branch.position)}};'
                f'let {item}={buffer}.borrow().cached({position});'
                f"if let Some({item})={item}{{{owner}.borrow_mut().branch.advance();break '{label} Some({item});}}"
                f'let {source}={{let mut state={buffer}.borrow_mut();if state.running{{{reentry};}}'
                f'state.running=true;state.source.clone()}};'
                f'let {pulled}={attempt};{buffer}.borrow_mut().running=false;'
                f"let Some({item})={pulled}? else{{break '{label} None;}};let {item}={stored};"
                f'{buffer}.borrow_mut().items.push_back({item}.clone());'
                f'{owner}.borrow_mut().branch.advance();Some({item})}}')
        return Expression(code, wanted)


RUNTIME = r'''
struct NativeTeeBuffer<C, T> {
    source: C,
    running: bool,
    start: usize,
    items: std::collections::VecDeque<T>,
    positions: std::collections::BTreeMap<usize, usize>,
}

impl<C, T> NativeTeeBuffer<C, T> {
    fn new(source: C) -> Self {
        Self { source, running: false, start: 0, items: std::collections::VecDeque::new(),
               positions: std::collections::BTreeMap::new() }
    }

    fn attach(&mut self, position: usize, count: usize) {
        *self.positions.entry(position).or_insert(0) += count;
    }

    fn detach(&mut self, position: usize) {
        let mut entry = match self.positions.entry(position) {
            std::collections::btree_map::Entry::Occupied(entry) => entry,
            _ => unreachable!("tee branch must own its position"),
        };
        if *entry.get() == 1 { entry.remove(); } else { *entry.get_mut() -= 1; }
        let oldest = self.positions.first_key_value().map_or(self.start + self.items.len(), |(key, _)| *key);
        self.items.drain(..oldest - self.start);
        self.start = oldest;
    }

    fn cached(&self, position: usize) -> Option<T> where T: Clone {
        self.items.get(position - self.start).cloned()
    }
}

struct NativeTeeBranch<C, T> {
    buffer: Rc<RefCell<NativeTeeBuffer<C, T>>>,
    position: usize,
}

impl<C, T> NativeTeeBranch<C, T> {
    fn advance(&mut self) {
        let mut buffer = self.buffer.borrow_mut();
        buffer.attach(self.position + 1, 1);
        buffer.detach(self.position);
        self.position += 1;
    }
}

impl<C, T> Drop for NativeTeeBranch<C, T> {
    fn drop(&mut self) { self.buffer.borrow_mut().detach(self.position); }
}
'''
