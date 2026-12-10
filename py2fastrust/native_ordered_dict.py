"""OrderedDict operations on the linked slots of the native hash map."""
from .native_types import EMPTY, TupleType, alternatives


METHODS = frozenset({'move_to_end', 'popitem'})


def _bind(name, positional, keywords):
    parameters = ('key', 'last') if name == 'move_to_end' else ('last',)
    count = len(positional) + len(keywords)
    maximum = len(parameters)
    if count > maximum:
        total_kind = 'arguments' if positional else 'keyword arguments'
        if maximum == 1:
            total_kind = total_kind.removesuffix('s')
        return None, f'TypeError: {name}() takes at most {maximum} {total_kind} ({count} given)'
    if name == 'move_to_end' and not positional and 'key' not in dict(keywords):
        return None, "TypeError: move_to_end() missing required argument 'key' (pos 1)"
    values = dict(zip(parameters, positional))
    for key, value in keywords:
        if key not in parameters:
            return None, f'TypeError: {name}() got an unexpected keyword argument {key!r}'
        if key in values:
            return None, f'TypeError: argument for {name}() given by name ({key!r}) and position ({parameters.index(key) + 1})'
        values[key] = value
    return values, None


def analyze_values(model, plan, node, name, kinds, arguments, keywords, environment, *, identity=None):
    from .native_classes import Cell
    from .native_mapping_method_callables import Invocation
    from .native_source_lengths import analyze_truth

    values, error = _bind(name, arguments, keywords)
    if error:
        return Invocation(model.cell(plan, node, EMPTY, identity=identity), error)
    last = values.get('last')
    if last is not None:
        analyze_truth(model, plan, node, last, environment, identity=('ordereddict_last', identity))
    if name == 'move_to_end':
        result = model.cell(plan, node, 'none', identity=identity)
    else:
        result = model.cell(plan, node, identity=identity)
        for kind in kinds:
            result_value = Cell('tuple', (kind.record.key, kind.record.value))
            model.namespace.contribute(result, result_value, node, force=True)
    return Invocation(result, ordered_truth_identity=identity)


def analyze(model, plan, node, receiver, arguments, keywords, environment):
    from .native_classes import ClassUnsupported, shape
    from .native_class_mappings import mapping_kind

    if node.func.attr not in METHODS:
        return None
    key = plan.index, id(node)
    sites = model.__dict__.setdefault('ordered_dict_method_sites', {})
    sites.pop(key, None)
    kinds = alternatives(shape(receiver))
    ordered = [kind for kind in kinds if mapping_kind(kind) and kind.record.flavor == 'OrderedDict']
    if not ordered:
        return None
    if len(ordered) != len(kinds):
        raise ClassUnsupported(node, 'mixing OrderedDict and other receivers needs versioned per-receiver mutation signature dispatch',
                               proof='finite OrderedDict method receiver dispatch')
    site = analyze_values(model, plan, node, node.func.attr, ordered, arguments, keywords, environment)
    sites[key] = site
    return site.result


def emit(emitter, node):
    from .call_semantics import normalize_call
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression

    site = getattr(emitter.model, 'ordered_dict_method_sites', {}).get((emitter.plan.index, id(node)))
    if site is None:
        return None
    setup, owner = emitter.capture(emitter.expression(node.func.value))
    normalized = normalize_call(node)
    captures = []
    for argument in normalized.evaluation_order:
        before, value = emitter.capture(emitter.expression(argument.expression))
        setup += before
        captures.append(value)
    wanted = emitter.kind(node)
    if site.error:
        value = _error(emitter, node, wanted, _string(site.error) + '.to_owned()')
    else:
        count = len(normalized.positional)
        keywords = [(item.name, value) for item, value in zip(normalized.keywords, captures[count:])]
        value = emit_values(emitter, node, node.func.attr, owner, captures[:count], keywords, wanted)
    return Expression('{' + setup + value.code + '}', wanted)


def emit_values(emitter, node, name, owner, arguments, keywords, wanted, *, identity=None):
    from .native_classes import Expression, shape
    from .native import _string
    from .native_class_mappings import canonical, query_canonical, key_supported, unhashable_leaf
    from .native_class_builtins import _error
    from .native_integer_digit_limits import guard_error_repr
    from .native_unions import project

    values, error = _bind(name, arguments, list(keywords))
    assert error is None
    last = emitter.fresh()
    flag = values.get('last')
    truth = 'true' if flag is None else emitter.truth(flag, node, identity=('ordereddict_last', identity))
    setup = f'let {last}={truth};'
    emitter.model.ordered_dict_methods_emitted = True

    def branch(kind, text):
        record = kind.record
        key_kind = shape(record.key)
        read, key, moved = (emitter.fresh() for _ in range(3))
        if name == 'popitem':
            hashed = canonical(emitter, Expression(f'(*{key}).clone()', key_kind))
            call = emitter.at(f'native_ordered_dict_popitem(&mut {read}.entries,&mut {read}.index,{last},|{key}|{hashed})', node)
            value = Expression(call, TupleType((key_kind, shape(record.value))))
            return f'{{let mut {read}=({text}).borrow_mut();let {read}=&mut *{read};' + emitter.coerce(value, wanted, node) + '}'

        requested = values['key']
        if not key_supported(requested.kind):
            from .native_classes import ClassUnsupported
            leaf = unhashable_leaf(requested.kind)
            if leaf is None:
                raise ClassUnsupported(node, 'OrderedDict.move_to_end needs a native hash/equality adapter for the supplied key',
                                       types=(('key', requested.kind),), proof='OrderedDict move key protocol')
            message = _string(f'TypeError: unhashable type: {leaf!r}') + '.to_owned()'
            return _error(emitter, node, wanted, message).code
        hashed = query_canonical(emitter, requested, key_kind)
        guard_error_repr(emitter, requested, node)
        message = 'format!("KeyError: {}",' + emitter.show(requested, node, True) + ')'
        failure = _error(emitter, node, wanted, message).code
        return (f'{{let {moved}=if let Some({key})={hashed}{{let mut {read}=({text}).borrow_mut();'
                f'if let Some(&slot)={read}.index.get(&{key}){{{read}.entries.move_to_end(slot,{last});true}}else{{false}}'
                f'}}else{{false}};if {moved}{{()}}else{{{failure}}}}}')

    return Expression('{' + setup + project(owner.kind, owner.code, branch) + '}', wanted)


def show(emitter, value, node):
    from .native_classes import Expression, shape

    record = value.kind.record
    before, owner = emitter.capture(value)
    rows, pieces, key, item = (emitter.fresh() for _ in range(4))
    shown_key = emitter.show(Expression(key, shape(record.key)), node, True)
    shown_item = emitter.show(Expression(item, shape(record.value)), node, True)
    return ('{' + before + f'let {rows}:Vec<_>={owner.code}.borrow().entries.iter().cloned().collect();'
            f'if {rows}.is_empty(){{"OrderedDict()".to_owned()}}else{{let mut {pieces}=Vec::new();'
            f'for ({key},{item}) in {rows}{{{pieces}.push(format!("{{}}: {{}}",{shown_key},{shown_item}));}}'
            f'format!("OrderedDict({{{{{{}}}}}})",{pieces}.join(", "))}}}}')


def runtime(model):
    return HELPERS if getattr(model, 'ordered_dict_methods_emitted', False) else ''


HELPERS = r'''
impl<T> NativeOrderedEntries<T> {
    fn move_to_end(&mut self, slot: usize, last: bool) {
        if slot == (if last { self.tail } else { self.head }) { return; }
        let previous = self.slots[slot].previous;
        let next = self.slots[slot].next;
        if previous == NATIVE_ENTRY_NONE { self.head = next; } else { self.slots[previous].next = next; }
        if next == NATIVE_ENTRY_NONE { self.tail = previous; } else { self.slots[next].previous = previous; }
        if last {
            self.slots[slot].previous = self.tail;
            self.slots[slot].next = NATIVE_ENTRY_NONE;
            self.slots[self.tail].next = slot;
            self.tail = slot;
        } else {
            self.slots[slot].previous = NATIVE_ENTRY_NONE;
            self.slots[slot].next = self.head;
            self.slots[self.head].previous = slot;
            self.head = slot;
        }
    }
}

fn native_ordered_dict_popitem<K,V,C,S,F>(entries: &mut NativeOrderedEntries<(K,V)>,
    index: &mut std::collections::HashMap<C,usize,S>, last: bool, canonical: F) -> Result<(K,V),String>
where C: Eq + std::hash::Hash, S: std::hash::BuildHasher, F: FnOnce(&K)->C {
    let slot = if last { entries.tail } else { entries.head };
    if slot == NATIVE_ENTRY_NONE { return Err("KeyError: 'dictionary is empty'".to_owned()); }
    let removed = index.remove(&canonical(&entries[slot].0));
    debug_assert_eq!(removed, Some(slot));
    Ok(entries.remove(slot))
}
'''
