"""Typed lazy batches retaining the original iterable's cursor."""
from functools import lru_cache
from itertools import batched as reference_batched

from .call_semantics import FunctionSignature
from .native_types import EMPTY, EmptyType, alternatives


SIGNATURE = FunctionSignature.declaration(('iterable', 'n'), keyword_only=('strict',), default_names=('strict',))
TRUTH = ('itertools_batched_strict',)
INDEX_KINDS = frozenset({'int', 'bool', 'int_bool', 'wide'})


@lru_cache(maxsize=None)
def binding_error(count, names):
    # Only inert placeholders reach the host builtin, to get its argument
    # binding errors without executing an original iterable or conversion.
    operands = ((), 1) + (False,) * max(0, count - 2)
    defaults = {'iterable': (), 'n': 1, 'strict': False}
    try:
        reference_batched(*operands[:count], **{name: defaults.get(name, False) for name in names})
    except TypeError as error:
        return 'TypeError: ' + str(error)
    return None


def analyze(model, plan, node, positional, keywords, environment, *, factory):
    from .native_classes import Cell, ClassUnsupported, domain, shape
    from .native_itertools import ToolCall
    from .native_iterator_hints import ABSENT
    from .native_source_lengths import analyze_truth

    error = binding_error(len(positional), tuple(name for name, _ in keywords))
    if error:
        return ToolCall(factory('none'), error=error)
    bound = SIGNATURE.bind(positional, keywords, {'strict': Cell('bool')}).by_name
    rank = shape(bound['n'])
    if rank is None:
        if not model.final:return ToolCall(factory())
        raise ClassUnsupported(node, 'itertools.batched needs a solved batch size representation', proof='batched signed-size argument')
    choices = alternatives(rank)
    if any(domain(kind) == 'object' for kind in choices):
        raise ClassUnsupported(node, 'itertools.batched with this batch size needs its source __index__ protocol', types=(('n', rank),), proof='batched signed-size argument')
    registry = model.iterators
    record = registry._record(plan, node, 'itertools_batched')
    record.adapter = BatchedState
    record.tool = 'batched'
    record.hint_protocol = ABSENT
    if not hasattr(record, 'batch_item'):
        record.batch_item = Cell()
        record.element = Cell('tuple_sequence', (record.batch_item,))
    if any(kind in INDEX_KINDS for kind in choices):
        analyze_truth(model, plan, node, bound['strict'], environment, identity=TRUTH)
        record.input_type = registry.source(plan, node, bound['iterable'], ('batched', record.index), environment=environment)
        registry._contribute(record.batch_item, registry.item(record.input_type), node)
    else:
        record.input_type = None
        registry._contribute(record.batch_item, Cell(EMPTY), node)
    model.materialized_tuple = True
    return ToolCall(factory(record.kind), record)


def _size(emitter, node, value):
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_unions import project

    def convert(kind, code):
        if isinstance(kind, EmptyType):
            return 'native_empty::<isize>(' + code + ')'
        current = Expression(code, kind)
        if kind not in INDEX_KINDS:
            message = 'format!("TypeError: \'{}\' object cannot be interpreted as an integer",' + _type_name(emitter, current, node) + ')'
            return emitter.at('Err::<isize,String>(' + message + ')', node)
        number = code if kind == 'wide' else emitter.number(current)
        signed = '(' + number + ').to_i128()' if kind == 'wide' or emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
        check = signed + '.and_then(|value|isize::try_from(value).ok()).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())'
        return emitter.at(check, node)

    return project(value.kind, value.code, convert)


def emit(emitter, node, call, positional, keywords):
    from .native_classes import Expression

    bound = SIGNATURE.bind(positional, keywords, {'strict': Expression('false', 'bool')}).by_name
    record = call.iterator
    record.emitted = True
    size = _size(emitter, node, bound['n'])
    if record.input_type is None:
        return Expression('{let _=' + size + ';unreachable!("invalid batch size")}', record.kind)
    rank, strict = emitter.fresh(), emitter.fresh()
    truth = emitter.truth(bound['strict'], node, identity=TRUTH)
    invalid = emitter.at('Err::<(),String>("ValueError: n must be at least one".to_owned())', node)
    cursor = emitter.model.iterators.construct(emitter, node, bound['iterable'], kind=record.input_type)
    before, cursor = emitter.capture(cursor)
    state = f'ClassIteratorState_{record.index}{{source:Some({cursor.code}),size:{rank} as usize,strict:{strict}}}'
    code = f'let {rank}={size};let {strict}={truth};if {rank}<1{{{invalid};}}' + before
    return Expression('{' + code + 'Rc::new(RefCell::new(' + state + '))}', record.kind)


class BatchedState:
    @staticmethod
    def owned(record):
        return () if record.input_type is None else (record.input_type,)

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        from .native_classes import Cell

        if record.input_type is not None:
            item = registry.demand(plan, node, Cell(record.input_type), environment, active + (record.index,))
            registry._contribute(record.batch_item, item, node)
        return record.element

    @staticmethod
    def may_call(registry, record, seen):
        return record.input_type is not None and registry.may_call(record.input_type, seen | {record.index})

    @staticmethod
    def fields(emitter, record):
        if record.input_type is None:return ''
        return 'source:Option<' + emitter.rust_type(record.input_type) + '>,size:usize,strict:bool'

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_classes import Expression, shape
        from .native_iterator_stop_policy import cleanup_pull
        from .native_statement_lifetimes import unbraced_expression

        record = value.kind.record
        wanted = shape(record.element)
        if record.input_type is None:
            return Expression('None::<'+emitter.rust_type(wanted)+'>', wanted)
        source, size, strict, state, batch, item = (emitter.fresh() for _ in range(6))
        owner = value.code
        label = 'batched_pull_' + emitter.fresh()
        cleanup = owner + '.borrow_mut().source=None;'
        pulled = registry.pull(emitter, node, Expression(source, record.input_type), active + (record.index,), stop='clear')
        pulled = Expression(unbraced_expression(pulled.code), pulled.kind)
        pulled = cleanup_pull(emitter, pulled, cleanup)
        stored = emitter.coerce(Expression(item, pulled.kind), shape(record.batch_item), node)
        # The Python tuple allocation occurs before any source pull. Account
        # for its three-word variable object header and pointer-sized entries
        # even when the typed payload has size zero.
        check = f'if {size}>(isize::MAX as usize)/std::mem::size_of::<usize>()-3{{Err("MemoryError".to_owned())}}else{{{batch}.try_reserve_exact({size}).map_err(|_|"MemoryError".to_owned())}}'
        reserve = emitter.at(check, node)
        incomplete = emitter.at('Err::<(),String>("ValueError: batched(): incomplete batch".to_owned())', node)
        captures = f'let ({source},{size},{strict})={{let {state}={owner}.borrow();({state}.source.clone(),{state}.size,{state}.strict)}};'
        code = "'" + label + ':{' + captures + f"let Some({source})={source} else{{break '{label} None;}};"
        code += f'let mut {batch}:Vec<{emitter.rust_type(shape(record.batch_item))}>=Vec::new();{reserve};'
        code += f'for _ in 0..{size}{{if let Some({item})={pulled.code}{{{batch}.push({stored});}}else{{{cleanup}'
        code += f"if {batch}.is_empty(){{break '{label} None;}}if {strict}{{{incomplete};}}break;}}}}"
        return Expression(code + 'Some(NativeTuple::from_vec(' + batch + '))}', wanted)
