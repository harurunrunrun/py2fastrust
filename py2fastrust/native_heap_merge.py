"""A lazy heapq.merge cursor over retained, statically typed inputs."""
from .native_types import EMPTY, alternatives


def analyze(model, plan, node, arguments, keywords, environment, factory):
    from .native_classes import Cell, ClassUnsupported, Environment, InstanceType, shape
    from .native_frame_heapq import HeapCall
    from .native_iterator_hints import ABSENT
    from .native_guard_flow import AnalysisPending

    options = dict(keywords)
    unknown = next((name for name in options if name not in {'key', 'reverse'}), None)
    if unknown is not None:
        return HeapCall(factory('none'), f'TypeError: merge() got an unexpected keyword argument {unknown!r}')
    key = shape(options.get('key', Cell('none')))
    reverse = shape(options.get('reverse', Cell('bool')))
    inputs = tuple(shape(value) for value in arguments)
    if (key is None or reverse is None or None in inputs) and not model.final:
        raise AnalysisPending()
    if key != 'none':
        raise ClassUnsupported(node, 'heapq.merge callable keys need deferred per-stream key calls and ordered errors',
                               types=(('key', key),), proof='lazy heap merge key protocol')
    if not all(kind in {'bool', 'int', 'int_bool', 'float', 'str', 'bytes', 'none'} for kind in alternatives(reverse)):
        raise ClassUnsupported(node, 'heapq.merge reverse needs deferred truth conversion; builtin real and text values or None are supported',
                               types=(('reverse', reverse),), proof='lazy heap merge reverse flag')
    for kind in inputs:
        if any(isinstance(source, InstanceType) or getattr(source, '_native_class_generator', False)
               for source in alternatives(kind)):
            raise ClassUnsupported(node, 'heapq.merge needs retainable builtin iterables or typed iterator handles; user iterable construction and ephemeral generator capture require deferred iteration in the merge frame',
                                   types=(('source', kind),), proof='retained heap merge source protocol')
    registry = model.iterators
    record = registry._record(plan, node, 'heap_merge')
    record.adapter = MergeState
    record.hint_protocol = ABSENT
    record.input_values = tuple(model.flow_copy(value) for value in arguments)
    inside = Environment(environment)
    record.input_types = tuple(registry.source(plan, node, value, ('heap_merge', index), environment=inside)
                               for index, value in enumerate(record.input_values))
    for source in record.input_types:
        registry._contribute(record.element, registry.item(source), node)
    if not arguments:
        registry._contribute(record.element, Cell(EMPTY), node)
    return HeapCall(factory(record.kind))


def emit(emitter, node, call, arguments, keywords):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression, shape

    kind = shape(call.result)
    if call.error:
        return _error(emitter, node, kind, _string(call.error) + '.to_owned()')
    record = kind.record
    record.emitted = True
    reverse = dict(keywords).get('reverse', Expression('false', 'bool'))
    fields = ['reverse:' + emitter.truth(reverse, node), 'started:false', 'running:false', 'done:false', 'heap:Vec::new()']
    for index, argument in enumerate(arguments):
        fields.extend((f'input_{index}:Some({argument.code})', f'cursor_{index}:None'))
    code = f'Rc::new(RefCell::new(ClassIteratorState_{record.index}{{' + ','.join(fields) + '}))'
    return Expression(code, kind)


class MergeState:
    @staticmethod
    def owned(record):
        from .native_classes import shape
        return (shape(record.element), *record.input_types, *(shape(value) for value in record.input_values))

    @staticmethod
    def may_call(registry, record, seen):
        return any(registry.may_call(source, seen | {record.index}) for source in record.input_types)

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        from .native_classes import Cell, Environment

        model = registry.model
        inside = Environment(environment)
        for source in record.input_types:
            item = registry.demand(plan, node, Cell(source), inside, active + (record.index,))
            registry._contribute(record.element, item, node)
        if MergeState.may_call(registry, record, frozenset()):
            record.demands[plan.index, id(node)] = True
            model.replace_environment(environment, model.join(environment, inside, node, 'heap_merge_pull'))
        return record.element

    @staticmethod
    def fields(emitter, record):
        from .native_classes import shape

        item = shape(record.element)
        rust_item = '()' if item is None else emitter.rust_type(item)
        fields = ['reverse:bool', 'started:bool', 'running:bool', 'done:bool', f'heap:Vec<({rust_item},usize)>']
        for index, (source, cursor) in enumerate(zip(record.input_values, record.input_types)):
            fields.extend((f'input_{index}:Option<{emitter.rust_type(shape(source))}>',
                           f'cursor_{index}:Option<{emitter.rust_type(cursor)}>'))
        return ','.join(fields)

    @staticmethod
    def source_pull(registry, emitter, node, record, index, handle, first, active):
        from .native_classes import Expression, shape

        source = record.input_values[index]
        cursor_kind = record.input_types[index]
        raw, cursor, item, next_item = (emitter.fresh() for _ in range(4))
        constructed = registry.construct(emitter, node, Expression(raw, shape(source)), kind=cursor_kind)
        pulled = registry.pull(emitter, node, Expression(cursor, cursor_kind), active + (record.index,), stop='clear')
        converted = emitter.coerce(Expression(item, pulled.kind), shape(record.element), node)
        code = (f'let {cursor}=if {first}{{'
                f'let {raw}={handle}.borrow_mut().input_{index}.take().unwrap();'
                f'let {cursor}={constructed.code};{handle}.borrow_mut().cursor_{index}=Some({cursor}.clone());{cursor}'
                f'}}else{{{handle}.borrow().cursor_{index}.as_ref().unwrap().clone()}};'
                f'let {next_item}=({pulled.code}).map(|{item}|{converted});')
        return code, next_item

    @staticmethod
    def pull(registry, emitter, node, iterator, active):
        from .native import _Expression
        from .native_classes import ClassUnsupported, Expression, shape
        from .native_frame_heapq import Comparator
        from .native_iterator_stop_policy import result
        from .native_tuple_sequences import has_total_order, total_order

        record = iterator.kind.record
        kind = shape(record.element)
        size = len(record.input_types)
        if size > 1 and not has_total_order(kind, kind):
            raise ClassUnsupported(node, 'heapq.merge needs a proved total order for these stream items; custom or unordered comparisons need a fallible stream comparator',
                                   types=(('item', kind),), proof='non-fallible heap merge item ordering')
        if size == 0:
            return Expression('None::<NativeEmpty>', kind)

        handle, first, outcome = iterator.code, emitter.fresh(), emitter.fresh()
        state, start, stop, winner, label = (emitter.fresh() for _ in range(5))
        before = (f'let {first}={{let mut {state}={handle}.borrow_mut();'
                  f'if {state}.running{{' + emitter.at('Err::<(),String>("ValueError: generator already executing".to_owned())', node) + ';}'
                  f'if {state}.done{{break \'{label} None;}}'
                  f'{state}.running=true;!std::mem::replace(&mut {state}.started,true)}};')

        if size == 1:
            body, item = MergeState.source_pull(registry, emitter, node, record, 0, handle, first, active)
            body += item
        else:
            compare = emitter.fresh()
            left, right, reverse, ordering = (emitter.fresh() for _ in range(4))
            item = emitter.rust_type(kind)
            order = total_order(Comparator(emitter), _Expression(f'{left}.0', kind, owned=False),
                                _Expression(f'{right}.0', kind, owned=False), node)
            body = (f'let {reverse}={handle}.borrow().reverse;let mut {compare}=|{left}:&({item},usize),{right}:&({item},usize)|{{'
                    f'let {ordering}={order};if {ordering}.is_eq(){{{left}.1<{right}.1}}'
                    f'else if {reverse}{{{ordering}.is_gt()}}else{{{ordering}.is_lt()}}}};')
            emitter.model.native_frame_heaps = getattr(emitter.model, 'native_frame_heaps', set()) | {'native_heapify'}
            reserve = emitter.at(f'{handle}.borrow_mut().heap.try_reserve_exact({size}).map_err(|_|"MemoryError: cannot allocate merge heap".to_owned())', node)
            body += (f'let ({start},{stop})=if {first}{{{reserve};(0usize,{size}usize)}}else{{'
                     f'let {winner}={handle}.borrow().heap[0].1;({winner},{winner}+1)}};')
            body += f'for index in {start}..{stop}{{match index{{'

            for index in range(size):
                pull, next_item = MergeState.source_pull(registry, emitter, node, record, index, handle, first, active)
                body += (f'{index}=>{{{pull}let mut {state}={handle}.borrow_mut();'
                         f'if {first}{{if let Some(item)={next_item}{{{state}.heap.push((item,{index}));}}'
                         f'else{{{state}.cursor_{index}=None;}}}}else{{'
                         f'if {state}.heap.len()==1{{return Ok({next_item});}}'
                         f'if let Some(item)={next_item}{{{state}.heap[0].0=item;}}'
                         f'else{{{state}.cursor_{index}=None;{state}.heap.swap_remove(0);}}'
                         f'native_heap_sink(&mut {state}.heap,0,&mut {compare});' + '}},')
            body += '_=>unreachable!("merge heap source index"),}}'
            body += f'if {first}{{native_heapify(&mut {handle}.borrow_mut().heap,{compare});}}'
            body += f'{handle}.borrow().heap.first().map(|head|head.0.clone())'

        # No RefCell borrow spans a source pull. On error the generator is closed.
        checked = f'{{{body}}}'
        expression = result(emitter, Expression(checked, kind))
        released = emitter.fresh()
        clear = ''.join(f'{state}.input_{index}.take(),{state}.cursor_{index}.take(),' for index in range(size))
        setup = (f'let {outcome}={expression};let {released}={{let mut {state}={handle}.borrow_mut();{state}.running=false;'
                 f'if matches!(&{outcome},Ok(Some(_))){{None}}else{{{state}.done=true;'
                 f'Some((std::mem::take(&mut {state}.heap),{clear}))}}}};drop({released});')
        return Expression("'" + label + ':{' + before + setup + outcome + '?}', kind)
