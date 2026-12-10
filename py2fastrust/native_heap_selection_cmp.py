"""CPython top-k traversal over typed entries with an implicit KeyWrapper."""
import ast

from .native_types import EmptyType, alternatives


def sorted_candidates(emitter, node, site, key, values, element, largest):
    from .native_classes import Expression
    from .native_cmp_keys import compare
    from .native_cmp_wrappers import factory_value
    from .native_float_sorting import sort_indices

    factory = factory_value(key)
    callback = site.comparators[key.kind]
    return sort_indices(emitter, node, values, str(largest).lower(), lambda first, second:
        compare(emitter, node, callback, factory, ast.Lt(),
                Expression(values + '[' + first + '].clone()', element),
                Expression(values + '[' + second + '].clone()', element)))


def extremum(emitter, node, site, key, element, largest, consume):
    from .native_classes import Expression
    from .native_cmp_keys import compare
    from .native_cmp_wrappers import factory_value

    best = emitter.fresh()
    callback = site.comparators[key.kind]
    factory = factory_value(key)
    op = ast.Gt() if largest else ast.Lt()

    def append(current, item):
        if isinstance(item.kind, EmptyType):return 'match ' + item.code + '{};'
        before, value = current.capture(Expression(current.coerce(item, element, node), element))
        previous = current.fresh()
        decision = compare(current, node, callback, factory, op,
                           Expression(value.code + '.clone()', element),
                           Expression(previous + '.clone()', element))
        return (before + 'let replace=match &' + best + '{Some(' + previous + ')=>' + decision + ',None=>true};'
                'if replace{' + best + '=Some(' + value.code + ');}')

    return ('let mut ' + best + ':Option<' + emitter.rust_type(element) + '>=None;'
            + consume(append) + 'class_list(' + best + '.into_iter().collect())')


def bounded(emitter, node, site, source, key, element, capacity, largest, consume):
    from .native_classes import ClassUnsupported, Expression
    from .native_class_calls import entry_result
    from .native_cmp_keys import compare
    from .native_cmp_wrappers import factory_value
    from .native_float_sorting import sort_indices
    from .native_class_iterators import iterator_kind
    from .native_statement_lifetimes import unbraced_expression

    if any(iterator_kind(kind) and kind.record.operation == 'source_next' for kind in alternatives(site.source)):
        raise ClassUnsupported(node, 'heap selection with cmp_to_key needs to call the retained source iterator __iter__ at each Python consumption boundary',
                               types=(('iterator', site.source),), proof='builtin retained top-k cursor protocol')
    if isinstance(element, EmptyType):
        body = consume(lambda current, item: 'match ' + item.code + '{};', active=capacity + '>0')
        return body + 'class_list(Vec::<NativeEmpty>::new())'

    callback = site.comparators[key.kind]
    factory = factory_value(key)
    synchronous = entry_result(emitter.model, emitter.plan)
    modes = getattr(emitter.model, 'native_cmp_heap_modes', None)
    if modes is None:
        modes = emitter.model.native_cmp_heap_modes = set()
    modes.add(synchronous)
    postfix = '' if synchronous else '_async'
    await_code = '' if synchronous else '.await'
    heap, ordinal, comparator = (emitter.fresh() for _ in range(3))
    entry = '(' + emitter.rust_type(element) + ',usize)'

    def decorated_less(current, a, b):
        left = Expression(a + '.0.clone()', element)
        right = Expression(b + '.0.clone()', element)
        equal = compare(current, node, callback, factory, ast.Eq(), left, right)
        less = compare(current, node, callback, factory, ast.Lt(), left, right)
        tiebreak = a + '.1' + ('>' if largest else '<') + b + '.1'
        return 'if ' + equal + '{' + tiebreak + '}else{' + unbraced_expression(less) + '}'

    a, b = emitter.fresh(), emitter.fresh()
    less = decorated_less(emitter, a, b) if largest else decorated_less(emitter, b, a)
    closure = ('|'+a+':'+entry+','+b+':'+entry+'|' if synchronous else 'async |'+a+':'+entry+','+b+':'+entry+'|')
    setup = ('let mut ' + heap + '=Vec::<' + entry + '>::new();let mut ' + ordinal + '=0_usize;'
             'let mut ' + comparator + '=' + closure + '{Ok::<bool,NativeError>(' + less + ')};')
    heapify = 'native_fallible_heapify_selection' + postfix + '(&mut ' + heap + ',&mut ' + comparator + ')' + await_code + '?;'
    sift = 'native_fallible_heap_sink_selection' + postfix + '(&mut ' + heap + ',0,&mut ' + comparator + ')' + await_code + '?;'

    def advance(current):
        return ordinal + '=' + current.at(ordinal + '.checked_add(1).ok_or_else(||"OverflowError: selection ordinal is too large".to_owned())', node) + ';'

    def reserve(current):
        return current.at(heap + '.try_reserve(1).map_err(|_|"MemoryError: cannot allocate selection heap".to_owned())', node) + ';'

    def fill(current, item):
        value = current.coerce(item, element, node)
        return reserve(current) + heap + '.push((' + value + ',' + ordinal + '));' + advance(current)

    def replace(current, item):
        before, value = current.capture(Expression(current.coerce(item, element, node), element))
        candidate, root = Expression(value.code + '.clone()', element), Expression(heap + '[0].0.clone()', element)
        left, right = (root, candidate) if largest else (candidate, root)
        better = compare(current, node, callback, factory, ast.Lt(), left, right)
        return (before + 'if ' + better + '{' + heap + '[0]=(' + value.code + ',' + ordinal + ');'
                + sift + advance(current) + '}')

    if getattr(source.kind, '_native_class_generator', False):
        def append(current, item):
            return ('if ' + heap + '.len()<' + capacity + '{' + fill(current, item) + 'if ' + heap + '.len()=='
                    + capacity + '{' + heapify + '}}else{' + replace(current, item) + '}')
        # A generator stays exhausted. The short initial batch can only reach the final sort.
        body = consume(append, active=capacity + '>0')
        body += 'if !' + heap + '.is_empty()&&' + heap + '.len()<' + capacity + '{' + heapify + '}'
    else:
        iterator = emitter.model.iterators.construct(emitter, node, source, kind=site.source)
        before, iterator = emitter.capture(iterator)
        initial = emitter.model.iterators.pull(emitter, node, iterator)
        remaining = emitter.model.iterators.pull(emitter, node, iterator)
        item = emitter.fresh()
        body = (before + 'for _ in 0..' + capacity + '{let Some(' + item + ')=(' + initial.code + ')else{break;};'
                + fill(emitter, Expression(item, initial.kind)) + '}'
                'if !' + heap + '.is_empty(){' + heapify + 'loop{let Some(' + item + ')=(' + remaining.code + ')else{break;};'
                + replace(emitter, Expression(item, remaining.kind)) + '}}')
    body += sort_indices(emitter, node, heap, str(largest).lower(), lambda first, second:
        decorated_less(emitter, heap + '[' + first + ']', heap + '[' + second + ']'))
    return setup + body + 'class_list(' + heap + '.into_iter().map(|(item,_)|item).collect())'


def runtime(model):
    modes = getattr(model, 'native_cmp_heap_modes', ())
    return '\n'.join(_kernel(synchronous=mode) for mode in sorted(modes))


def _kernel(*, synchronous):
    prefix = '' if synchronous else 'async '
    suffix = '' if synchronous else '_async'
    await_code = '' if synchronous else '.await'
    callback = 'FnMut' if synchronous else 'std::ops::AsyncFnMut'
    return (KERNEL.replace('@PREFIX@', prefix).replace('@SUFFIX@', suffix)
            .replace('@AWAIT@', await_code).replace('@CALLBACK@', callback))


# Adapted from CPython 3.14 Modules/_heapqmodule.c (PSF License Version 2).
# These entries live in a private Vec, inaccessible to the source callback.
KERNEL = r'''
@PREFIX@fn native_fallible_heap_sink_selection@SUFFIX@<T:Clone,F:@CALLBACK@(T,T)->ClassResult<bool>>(
    heap:&mut [T], floor:usize, less:&mut F,
)->ClassResult<()> {
    let mut cursor=floor;
    while cursor<heap.len()/2 {
        let mut child=cursor*2+1;
        if child+1<heap.len()&&!less(heap[child].clone(),heap[child+1].clone())@AWAIT@? {
            child+=1;
        }
        heap.swap(cursor,child);
        cursor=child;
    }
    while cursor>floor {
        let parent=(cursor-1)/2;
        if !less(heap[cursor].clone(),heap[parent].clone())@AWAIT@? { break; }
        heap.swap(cursor,parent);
        cursor=parent;
    }
    Ok(())
}
@PREFIX@fn native_fallible_heapify_selection@SUFFIX@<T:Clone,F:@CALLBACK@(T,T)->ClassResult<bool>>(
    heap:&mut [T], less:&mut F,
)->ClassResult<()> {
    let parents=heap.len()/2;
    if heap.len()<=2500 {
        for root in (0..parents).rev() {
            native_fallible_heap_sink_selection@SUFFIX@(heap,root,less)@AWAIT@?;
        }
    } else {
        let row_start=(1_usize<<(usize::BITS-1-(parents+1).leading_zeros()))-1;
        for root in (parents/2..row_start).rev().chain((row_start..parents).rev()) {
            let mut parent=root;
            loop {
                native_fallible_heap_sink_selection@SUFFIX@(heap,parent,less)@AWAIT@?;
                if parent%2==0 { break; }
                parent/=2;
            }
        }
    }
    Ok(())
}
'''
