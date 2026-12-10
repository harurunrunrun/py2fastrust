"""CPython's operator.length_hint over typed values and iterator providers."""

from .native_types import EMPTY, EmptyType, alternatives


CONSUMER = 'operator.length_hint'
DEFAULT_INDEX = ('length_hint_default',)
LENGTH = ('operator_length_hint',)
SIZED = frozenset({'list', 'tuple', 'tuple_sequence', 'str', 'bytes', 'range', 'dict',
                   'dict_view', 'set', 'deque', 'array', 'bytearray', 'memoryview'})
UNSIZED = frozenset({'int', 'bool', 'int_bool', 'float', 'complex', 'none', 'function',
                     'builtin_type', 'builtin_singleton', 'exception_class', 'exception_value',
                     'generator', 'random', 'slice'})


def _source_kind(kind):
    from .native_class_iterators import iterator_kind
    from .native_classes import InstanceType

    if isinstance(kind, InstanceType):
        return kind
    if iterator_kind(kind) and kind.record.operation == 'source_next':
        return kind.record.instance_kind
    return None


def _validate_cursor(node, kind):
    from .native_classes import ClassUnsupported
    from .native_class_iterators import iterator_kind
    from .native_iterator_hints import ABSENT, REPEAT, IndexedOwnerHint, SourceHint

    if not iterator_kind(kind):
        return False
    provider = kind.record.hint_protocol
    if provider in (ABSENT, REPEAT) or isinstance(provider, (IndexedOwnerHint, SourceHint)):
        return True
    raise ClassUnsupported(node, 'operator.length_hint needs a typed remaining-length or absent-slot certificate for this iterator provider',
                           types=(('iterator', kind),), proof='registered iterator length hint with caller default')


def _analyze_default(model, plan, node, value, environment):
    from .native_classes import ClassUnsupported, Environment, shape
    from .native_index_protocol import has_source_index
    from .native_source_lengths import analyze_slot

    choices = alternatives(shape(value))
    if not any(has_source_index(model, kind) for kind in choices):
        return
    continuation = None
    for kind in choices:
        branch = Environment(environment)
        if has_source_index(model, kind):
            site = analyze_slot(model, plan, node, model.cell_for_kind(kind), branch,
                                '__index__', identity=DEFAULT_INDEX)
            result = shape(site.callback.result)
            if any(part in {'bool', 'int_bool'} for part in alternatives(result)):
                raise ClassUnsupported(node, 'operator.length_hint default __index__ can return bool; Python emits a DeprecationWarning for this conversion',
                                       types=(('__index__ result', result),), proof='source index return warning protocol')
        continuation = branch if continuation is None else model.join(continuation, branch, node, 'length_hint_index')
    model.replace_environment(environment, continuation)


def analyze(model, plan, node, positional, keywords, environment, factory):
    from .native_classes import ClassUnsupported, Environment, domain, shape
    from .native_source_lengths import analyze_slot
    from .native_operator_binary import OperatorCall

    if keywords:
        error = 'TypeError: _operator.length_hint() takes no keyword arguments'
    elif len(positional) < 1:
        error = 'TypeError: length_hint expected at least 1 argument, got 0'
    elif len(positional) > 2:
        error = f'TypeError: length_hint expected at most 2 arguments, got {len(positional)}'
    else:
        error = None
    if error is not None:
        model.exceptions.require(node)
        return OperatorCall(factory(EMPTY), error)
    if len(positional) == 2:
        _analyze_default(model, plan, node, positional[1], environment)
    source = shape(positional[0])
    if source is None and not model.final:
        return OperatorCall(factory())
    continuation = None
    for kind in alternatives(source):
        branch = Environment(environment)
        instance = _source_kind(kind)
        if instance is not None:
            value = model.cell_for_kind(instance)
            size = analyze_slot(model, plan, node, value, branch, '__len__', identity=LENGTH)
            hint_environment = Environment(branch)
            hint = analyze_slot(model, plan, node, value, hint_environment, '__length_hint__', identity=LENGTH)
            if hint is not None:
                branch = hint_environment if size is None else model.join(branch, hint_environment, node, 'length_hint_fallback')
        elif not _validate_cursor(node, kind) and domain(kind) not in SIZED | UNSIZED and not isinstance(kind, EmptyType):
            raise ClassUnsupported(node, 'operator.length_hint needs the typed length slot or proof that both length slots are absent',
                                   types=(('value', kind),), proof='canonical length or missing hint protocol')
        continuation = branch if continuation is None else model.join(continuation, branch, node, 'length_hint_receiver')
    if continuation is not None:
        model.replace_environment(environment, continuation)
    model.exceptions.require(node)
    return OperatorCall(factory('int'))


def _default(emitter, node, value):
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_index_conversion import ssize_index
    from .native_index_protocol import has_source_index
    from .native_source_lengths import emit_slot, sites
    from .native_unions import project

    def branch(kind, code):
        current = Expression(code, kind)
        if isinstance(kind, EmptyType):
            return f'native_empty::<isize>({code})'
        if not has_source_index(emitter.model, kind):
            return ssize_index(emitter, node, current)
        site = sites(emitter.model)[emitter.plan.index, id(node), kind, '__index__', DEFAULT_INDEX]
        setup, number = emit_slot(emitter, node, current, site)

        def check(result_kind, result):
            converted = Expression(result, result_kind)
            if isinstance(result_kind, EmptyType):
                return f'native_empty::<isize>({result})'
            if result_kind == 'int':
                return ssize_index(emitter, node, converted)
            message = 'format!("TypeError: __index__ returned non-int (type {})",' + _type_name(emitter, converted, node) + ')'
            return emitter.at(f'Err::<isize,String>({message})', node)

        return '{' + setup + project(number.kind, number.code, check) + '}'

    return project(value.kind, value.code, branch)


def _source_hint(emitter, node, value, fallback):
    from .native_builtin_singletons import NOT_IMPLEMENTED
    from .native_class_builtins import _error, _type_name
    from .native_class_calls import entry_result
    from .native_classes import Expression
    from .native_index_conversion import ssize_index
    from .native_source_lengths import _suppressed, emit_optional_length, emit_slot, sites
    from .native_unions import project

    def hint():
        site = sites(emitter.model).get((emitter.plan.index, id(node), value.kind, '__length_hint__', LENGTH))
        if site is None:
            return fallback
        setup, result = emit_slot(emitter, node, value, site)
        result_type = emitter.rust_type(result.kind)
        run = setup + f'Ok::<{result_type},NativeError>({result.code})'
        call = f'(||{{{run}}})()' if entry_result(emitter.model, emitter.plan) else f'(async{{{run}}}).await'
        local = emitter.fresh()

        def convert(kind, code):
            if kind == NOT_IMPLEMENTED:
                return fallback
            if isinstance(kind, EmptyType):
                return f'native_empty::<NativeInt>({code})'
            checked = Expression(code, kind)
            if kind not in {'int', 'bool', 'int_bool'}:
                name = _type_name(emitter, checked, node)
                message = f'format!("TypeError: __length_hint__ must be an integer, not {{}}",{name})'
                return _error(emitter, node, 'int', message).code
            size = ssize_index(emitter, node, checked)
            invalid = _error(emitter, node, 'int', '"ValueError: __length_hint__() should return >= 0".to_owned()').code
            return f'{{let hint={size};if hint<0{{{invalid}}}else{{class_from_usize(hint as usize)}}}}'

        matches = _suppressed(emitter.model, ('TypeError',))
        frame = f'({node.lineno},{emitter.location_code()})'
        clean = f'if error.frames.last()==Some(&{frame}){{error.frames.pop();}}'
        if emitter.model.exceptions.used:
            clean += 'class_exception_sync(&error);'
        return (f'match {call}{{Ok({local})=>{project(result.kind, local, convert)},'
                f'Err(mut error)if {matches}=>{{{clean}{fallback}}},Err(error)=>return Err(error)}}')

    size = emit_optional_length(emitter, node, value, identity=LENGTH, suppressed=('TypeError',))
    return f'match {size}{{Some(size)=>class_from_usize(size),None=>{hint()}}}'


def emit(emitter, node, positional):
    from .native_class_iterators import iterator_kind
    from .native_classes import Expression, domain
    from .native_iterator_hints import ABSENT, REPEAT, emit as cursor_hint
    from .native_list_extend import hint_value
    from .native_unions import project

    setup = ''
    fallback = emitter.literal(0)
    if len(positional) == 2:
        default = emitter.fresh()
        setup = f'let {default}={_default(emitter, node, positional[1])};'
        fallback = f'Int::from_i128({default} as i128)' if emitter.model.integer == 'bigint' else f'({default} as NativeInt)'

    def branch(kind, code):
        value = Expression(code, kind)
        if isinstance(kind, EmptyType):
            return f'native_empty::<NativeInt>({code})'
        instance = _source_kind(kind)
        if instance is not None:
            if iterator_kind(kind):
                owner = emitter.fresh()
                hint = _source_hint(emitter, node, Expression(owner, instance), fallback)
                return f'{{let {owner}=({code}).borrow().source.clone();{hint}}}'
            return _source_hint(emitter, node, value, fallback)
        if iterator_kind(kind):
            provider = kind.record.hint_protocol
            if provider is ABSENT:
                return fallback
            if provider is REPEAT:
                return f'({code}).borrow().remaining.map(class_from_usize).unwrap_or_else(||{fallback})'
            size = cursor_hint(emitter, node, value)
        elif domain(kind) == 'memoryview':
            from .native_memoryview import length
            size = length(emitter, node, value)
        elif domain(kind) in SIZED:
            size = hint_value(emitter, node, value, consumer=CONSUMER)
        else:
            return fallback
        return f'class_from_usize({size})'

    source = positional[0]
    code = project(source.kind, source.code, branch)
    return Expression('{' + setup + code + '}' if setup else code, 'int')
