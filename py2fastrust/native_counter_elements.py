"""Counter.elements() as a lazy cursor (Lib/collections/__init__.py, 3.14).

``chain.from_iterable(starmap(repeat, self.items()))``: the dictionary items
cursor is advanced only after the current key's repetitions are used up, so a
count is read when its key is reached, non-positive counts repeat nothing,
and a dictionary resized during iteration raises CPython's RuntimeError.
"""


def analyze(model, plan, node, receiver, arguments, keywords):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives
    from .native_iterator_hints import ABSENT
    kinds = alternatives(shape(receiver))
    if arguments or keywords:
        raise ClassUnsupported(node, 'Counter.elements takes no arguments; this binding needs the TypeError path', proof='Counter.elements argument binding')
    if len(kinds) != 1:
        raise ClassUnsupported(node, 'Counter.elements over a union of Counters needs per-alternative cursor state', types=(('receiver', shape(receiver)),), proof='Counter.elements pull-state protocol')
    counter = kinds[0]
    registry = model.iterators
    record = registry._record(plan, node, 'counter_elements')
    record.hint_protocol = ABSENT
    record.adapter = CounterElements
    record.tool = 'counter_elements'
    record.counter = counter
    registry._contribute(record.element, counter.record.key, node)
    return model.cell(plan, node, record.kind)


def emit(emitter, node, owner):
    from .native_classes import Expression
    record = emitter.model.iterators.sites.get((emitter.plan.index, id(node), 'counter_elements', None))
    if record is None:return None
    record.emitted = True
    emitter.model.mappings.views.require_positions(owner.kind, node)
    state = ('Rc::new(RefCell::new(ClassIteratorState_' + str(record.index) + '{cursor:Some(ClassMappingCursor::new((' + owner.code
             + ').clone())),key:None,remaining:0}))')
    return Expression(state, record.kind)


class CounterElements:
    @staticmethod
    def owned(record):
        return (record.counter,)

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        return record.element

    @staticmethod
    def may_call(registry, record, seen):
        return False

    @staticmethod
    def fields(emitter, record):
        from .native_classes import shape
        from .native_class_mappings import canonical_type
        counter = record.counter.record
        key = shape(counter.key)
        payload = 'RefCell<NativeKeyDict<' + emitter.rust_type(key) + ',' + emitter.rust_type(shape(counter.value)) + ',' + canonical_type(key) + '>>'
        return 'cursor:Option<ClassMappingCursor<' + payload + '>>,key:Option<' + emitter.rust_type(key) + '>,remaining:u128'

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_classes import Expression, shape
        record = value.kind.record
        label = 'counter_elements_' + emitter.fresh()
        pair, count = emitter.fresh(), emitter.fresh()
        positive = ('if ' + count + '.is_negative(){0}else{' + count + '.to_i128().map_or(u128::MAX,|value|value as u128)}'
                    if emitter.model.integer == 'bigint' else 'if (' + count + ' as i128)<0{0}else{' + count + ' as u128}')
        kind = shape(record.counter.record.value)
        from .native_unions import project,union_kind
        def repeat_count(branch,code):
            if branch=='float':
                error=emitter.at('Err::<NativeInt,String>("TypeError: \'float\' object cannot be interpreted as an integer".to_owned())',node)
                return '{'+value.code+'.borrow_mut().cursor=None;'+error+'}'
            return emitter.number(Expression('('+code+').clone()',branch))
        stored=pair+'.1'
        number = project(kind,stored,repeat_count) if union_kind(kind) else repeat_count(kind,stored)
        advance = emitter.at('{let mut state=' + value.code + '.borrow_mut();'
                             'let pulled=state.cursor.as_mut().map_or(Ok(None),|cursor|cursor.next(|key,value|(key.clone(),value.clone())));'
                             'if !matches!(&pulled,Ok(Some(_))){state.cursor=None;}pulled}', node)
        code = ("'" + label + ':{loop{{let mut state=' + value.code + '.borrow_mut();if state.remaining>0{state.remaining-=1;break \''
                + label + ' state.key.clone();}}match ' + advance + '{None=>break \'' + label + ' None,Some(' + pair + ')=>{let ' + count
                + '=' + number + ';let mut state=' + value.code + '.borrow_mut();state.remaining=' + positive
                + ';state.key=Some(' + pair + '.0);}}}}')
        return Expression(code, shape(record.element))
