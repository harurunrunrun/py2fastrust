"""Deque searches invoking source equality follow CPython's mutation checks."""

def analyze(model, plan, node, kind, needle, environment):
    from .native_list_rich_search import analyze_item_equality
    return analyze_item_equality(model, plan, node, ('deque_search', kind.index), kind.record.element, needle, environment)


def emit(emitter, node, kind, owner, name, arguments):
    from .native import _string
    from .native_classes import Expression, shape
    from .native_list_rich_search import _equal
    from .native_sequence_methods import _index_bound

    state, size, start, stop, position, item, matched, result, read = (emitter.fresh() for _ in range(9))
    setup = ''
    if name == 'index' and len(arguments) > 1:
        adapter = emitter.sequence_adapter(node)
        lower = _index_bound(adapter, arguments[1], None, node)
        setup += f'let {start}={lower};'
        if len(arguments) > 2:
            upper = _index_bound(adapter, arguments[2], None, node)
            setup += f'let {stop}={upper};'
    setup += f'let ({state},{size})={{let {read}={owner}.borrow();({read}.state,{read}.len())}};'
    if name == 'index' and len(arguments) > 1:
        setup += f'let {start}=native_deque_bound({size},{start});'
    else:
        setup += f'let {start}=0_usize;'
    limit = f'native_deque_bound({size},{stop})' if name == 'index' and len(arguments) > 2 else size
    if name == 'count':
        setup += f'let mut {result}=0_usize;'
    else:
        setup += f'let mut {result}=None;'
    compare = _equal(emitter, node, ('deque_search', kind.index),
                     Expression(item, shape(kind.record.element)), arguments[0])
    loop = (f'for {position} in {start}..{limit}{{let {item}={{let {read}={owner}.borrow();{read}.values[{position}].clone()}};'
            f'let {matched}={compare};drop({item});')
    select = f'if {matched}{{{result}=Some({position});break;}}'
    if name == 'index':
        loop += select
    error_type = 'IndexError' if name == 'remove' else 'RuntimeError'
    message = _string(f'{error_type}: deque mutated during iteration')
    mutated = emitter.at(f'Err::<(),String>({message}.to_owned())', node)
    loop += f'if {owner}.borrow().state!={state}{{{mutated};}}'
    if name == 'count':
        return Expression('{' + setup + loop + f'{result}+=usize::from({matched});}}class_from_usize({result})}}', 'int')
    if name == 'remove':
        loop += select
    missing = _string(f'ValueError: deque.{name}(x): x not in deque')
    located = emitter.at(f'{result}.ok_or_else(||{missing}.to_owned())', node)
    if name == 'index':
        return Expression('{' + setup + loop + '}class_from_usize(' + located + ')}', 'int')
    return Expression('{' + setup + loop + f'}}let {position}={located};{owner}.borrow_mut().remove_at({position});()}}', 'none')
