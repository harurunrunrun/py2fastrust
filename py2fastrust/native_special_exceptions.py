"""Special constructor layouts following CPython Objects/exceptions.c."""

from .native_types import EmptyType, TupleType, alternatives


# Linux errno values used by CPython's exception map. Selection requires an
# actual Python integer (including bool), rather than numeric equality.
ERRNO_SUBCLASSES = {
    1: 'PermissionError', 2: 'FileNotFoundError', 3: 'ProcessLookupError',
    4: 'InterruptedError', 10: 'ChildProcessError', 11: 'BlockingIOError',
    13: 'PermissionError', 17: 'FileExistsError', 20: 'NotADirectoryError',
    21: 'IsADirectoryError', 32: 'BrokenPipeError', 103: 'ConnectionAbortedError',
    104: 'ConnectionResetError', 108: 'BrokenPipeError', 110: 'TimeoutError',
    111: 'ConnectionRefusedError', 114: 'BlockingIOError', 115: 'BlockingIOError',
}
CONNECTION_ERRORS = frozenset({'BrokenPipeError', 'ConnectionAbortedError',
                              'ConnectionRefusedError', 'ConnectionResetError'})
OS_PARENTS = {'OSError': 'Exception', 'ConnectionError': 'OSError'}
OS_PARENTS.update({name: 'ConnectionError' if name in CONNECTION_ERRORS else 'OSError'
                   for name in sorted(set(ERRNO_SUBCLASSES.values()))})
INTEGERS = frozenset({'int', 'bool', 'int_bool', 'wide'})
NUMBERS = INTEGERS | {'float', 'complex'}


def os_error(record):
    return record.owner.ordinal is None and record.owner.name in OS_PARENTS


def decoder(record):
    return record.owner.ordinal is None and record.owner.name == 'UnicodeDecodeError'


def parsed_os(record):
    return os_error(record) and 2 <= len(record.arguments) <= 5


def dynamic_os(record):
    from .native_classes import shape

    return (parsed_os(record) and record.owner.name == 'OSError'
            and any(kind in INTEGERS for kind in alternatives(shape(record.arguments[0]))))


def possible_names(record):
    if dynamic_os(record):
        return frozenset(ERRNO_SUBCLASSES.values()) | {'OSError'}
    return {record.owner.name}


def live_text(record):
    from .native_classes import shape
    from .native_types import immutable

    return (record.owner.name == 'KeyError' or os_error(record)) and any(
        not immutable(shape(value)) for value in record.arguments)


def _is_filename(record, kind):
    """Whether a supplied third argument occupies OSError.filename."""
    if kind == 'none':
        return False
    if kind in NUMBERS:
        owners = possible_names(record)
        if owners == {'BlockingIOError'}:
            return False
        if 'BlockingIOError' in owners:
            return None
    return True


def _filename_choices(record):
    from .native_classes import shape

    if not parsed_os(record) or len(record.arguments) < 3:
        return {False}
    choices = {_is_filename(record, kind) for kind in alternatives(shape(record.arguments[2]))}
    return {False, True} if None in choices else choices


def argument_layouts(record, raw):
    if not parsed_os(record) or len(raw.fields) < 3:
        return (raw,)
    choices = _filename_choices(record)
    return tuple(layout for enabled, layout in ((True, TupleType(raw.fields[:2])), (False, raw))
                 if enabled in choices)


def _integer(emitter, value):
    if value.kind == 'wide' or emitter.model.integer == 'bigint':
        return f'({emitter.number(value)}).to_i128()'
    return f'Some(({emitter.number(value)}) as i128)'


def _errno(emitter, value):
    from .native_classes import Expression
    from .native_unions import project

    def branch(kind, code):
        return _integer(emitter, Expression(code, kind)) if kind in INTEGERS else 'None::<i128>'
    return project(value.kind, value.code, branch)


def _os_initialize(emitter, node, record, arguments):
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_unions import project

    kind, written = emitter.fresh(), emitter.fresh()
    actual = f'ClassExceptionKind::{record.owner.rust_name}'
    if dynamic_os(record):
        tags = ','.join(f'Some({errno})=>ClassExceptionKind::{name}' for errno, name in ERRNO_SUBCLASSES.items())
        actual = f'match {_errno(emitter, arguments[0])}{{{tags},_=>ClassExceptionKind::OSError}}'
    setup = f'let {kind}={actual};'
    value = 'None'
    if len(arguments) >= 3 and 'BlockingIOError' in possible_names(record):
        def branch(leaf, code):
            selected = Expression(code, leaf)
            if leaf in INTEGERS:
                error = '"ValueError: cannot fit \'int\' into an index-sized integer".to_owned()'
                size = emitter.at(_integer(emitter, selected) + f'.and_then(|n|isize::try_from(n).ok()).ok_or_else(||{error})', node)
                return f'Some({size})'
            if leaf in NUMBERS:
                name = _type_name(emitter, selected, node)
                message = f'format!("TypeError: \'{{}}\' object cannot be interpreted as an integer",{name})'
                return emitter.at(f'Err::<Option<isize>,String>({message})', node)
            return 'None'

        third = arguments[2]
        selection = project(third.kind, third.code, branch)
        value = f'if {kind}==ClassExceptionKind::BlockingIOError{{{selection}}}else{{None}}'
    setup += f'let {written}={value};'
    return setup, f',actual:{kind},written:{written}'


def _validated(emitter, node, value, expected, message):
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_unions import project

    if all(kind == expected for kind in alternatives(value.kind)):
        return ''

    def branch(kind, code):
        if isinstance(kind, EmptyType):
            return 'native_empty::<()>('+code+')'
        if kind == expected:
            return '()'
        name = '"None"' if kind == 'none' and expected == 'str' else _type_name(emitter, Expression(code, kind), node)
        return emitter.at(f'Err::<(),String>(format!({message},{name}))', node)
    return 'let _='+project(value.kind, value.code, branch)+';'


def initialize(emitter, node, record, arguments):
    from .native_index_conversion import ssize_index

    if parsed_os(record):
        return _os_initialize(emitter, node, record, arguments)
    if not decoder(record) or len(arguments) != 5:
        return '', ''
    start, end = emitter.fresh(), emitter.fresh()
    prefix = _validated(emitter, node, arguments[0], 'str',
                        '"TypeError: argument 1 must be str, not {}"')
    reason = _validated(emitter, node, arguments[4], 'str',
                        '"TypeError: argument 5 must be str, not {}"')
    content = _validated(emitter, node, arguments[1], 'bytes',
                         '"TypeError: a bytes-like object is required, not \'{}\'"')
    setup = (f'{prefix}let {start}={ssize_index(emitter,node,arguments[2])};'
             f'let {end}={ssize_index(emitter,node,arguments[3])};{reason}{content}')
    return setup, f',start:{start},end:{end}'


def payload_fields(record):
    if parsed_os(record):
        return ',actual:ClassExceptionKind,written:Option<isize>'
    if decoder(record) and len(record.arguments) == 5:
        return ',start:isize,end:isize'
    return ''


def identity_code(record):
    from .native import _string

    if not parsed_os(record):
        return 'ClassExceptionKind::'+record.owner.rust_name, _string(record.owner.name)
    if not dynamic_os(record):
        return 'self.actual', _string(record.owner.name)
    labels = ','.join('ClassExceptionKind::'+name+'=>'+_string(name) for name in sorted(possible_names(record)))
    return 'self.actual', f'match self.actual{{{labels},_=>unreachable!("OSError subtype")}}'


def _none(kind, code):
    from .native_unions import project

    return project(kind, code, lambda item, _: str(item == 'none').lower())


def _filename_present(record, arguments, payload='self'):
    if len(arguments) < 3:
        return 'false'
    choices = _filename_choices(record)
    if choices == {True}:
        return 'true'
    if choices == {False}:
        return 'false'
    return f'({payload}).written.is_none()&&!({_none(arguments[2].kind, arguments[2].code)})'


def _decoder_string(arguments):
    from .native import _string
    from .native_unions import project

    def borrow(index, kind, suffix):
        return project(arguments[index].kind, f'self.args.{index}', lambda member, code:
                       f'({code}).{suffix}()' if member == kind else 'unreachable!("validated decode argument")')
    # The selected text/bytes are borrowed from the payload, not copied.
    encoding = borrow(0, 'str', 'as_str')
    content = borrow(1, 'bytes', 'as_slice')
    reason = borrow(4, 'str', 'as_str')
    one = _string("'{}' codec can't decode byte 0x{:02x} in position {}: {}")
    span = _string("'{}' codec can't decode bytes in position {}-{}: {}")
    return (f'{{let encoding:&str={encoding};let bytes:&[u8]={content};let reason:&str={reason};'
            'let start=self.start;let end=self.end;'
            'if start>=0&&(start as usize)<bytes.len()&&end==start+1{'
            f'format!({one},encoding,bytes[start as usize],start,reason)'
            f'}}else{{format!({span},encoding,start,end.wrapping_sub(1),reason)}}}}')


def text(emitter, record, arguments, ordinary):
    if decoder(record):
        return _decoder_string(arguments) if len(arguments) == 5 else ordinary
    if record.owner.name == 'KeyError' and len(arguments) == 1:
        return emitter.show(arguments[0], record.node, True)
    if not parsed_os(record):
        return ordinary
    first, second = (emitter.show(value, record.node) for value in arguments[:2])
    base = f'format!("[Errno {{}}] {{}}",{first},{second})'
    filename = _filename_present(record, arguments)
    if filename == 'false':
        return base
    represented = emitter.show(arguments[2], record.node, True)
    suffix = ''
    if len(arguments) == 5:
        rendered = emitter.show(arguments[4], record.node, True)
        suffix = f'if !({_none(arguments[4].kind, arguments[4].code)}){{text.push_str(" -> ");text.push_str(&({rendered}));}}'
    body = f'let mut text={base};text.push_str(": ");text.push_str(&({represented}));{suffix}text'
    return '{'+body+'}' if filename == 'true' else f'if {filename}{{{body}}}else{{{base}}}'


def repr_arguments(emitter, record, arguments):
    represented = [emitter.show(value, record.node, True) for value in arguments]
    def join(values):
        return 'vec!['+','.join(values)+'].join(", ")' if values else 'String::new()'
    if parsed_os(record) and len(arguments) >= 3:
        filename = _filename_present(record, arguments)
        if filename == 'true':
            return join(represented[:2])
        if filename != 'false':
            return f'if {filename}{{{join(represented[:2])}}}else{{{join(represented)}}}'
    return join(represented)


def emit_args(emitter, node, record, payload, raw, wanted):
    from .native_classes import Expression

    layouts = argument_layouts(record, raw)
    ordinary = lambda: emitter.coerce(Expression(f'({payload}).args.clone()', raw), wanted, node)
    if layouts == (raw,):
        return ordinary()
    trimmed = emitter.coerce(Expression(f'(({payload}).args.0.clone(),({payload}).args.1.clone())', layouts[0]), wanted, node)
    if len(layouts) == 1:
        return trimmed
    arguments = [Expression(f'({payload}).args.{i}.clone()', kind) for i, kind in enumerate(raw.fields)]
    return f'if {_filename_present(record, arguments, payload)}{{{trimmed}}}else{{{ordinary()}}}'


def field_kinds(model, record, raw, name):
    if decoder(record) and len(raw.fields) == 5:
        fields = {'encoding': 'str', 'object': 'bytes', 'start': 'int', 'end': 'int', 'reason': 'str'}
        return (fields[name],) if name in fields else ()
    if os_error(record):
        positions = {'errno': 0, 'strerror': 1, 'filename': 2, 'filename2': 4}
        if name == 'characters_written':
            return ('int',)
        if name in positions:
            index = positions[name]
            if not parsed_os(record) or index >= len(raw.fields):
                return ('none',)
            kinds = (raw.fields[index],)
            if index >= 2:
                filename = _filename_choices(record)
                if filename == {False}:
                    return ('none',)
                if False in filename:
                    kinds += ('none',)
            return kinds
    return ()


def emit_field(emitter, node, record, payload, raw, wanted):
    from .native_classes import Expression
    from .native_unions import project

    name = node.attr
    if not field_kinds(emitter.model, record, raw, name):
        return None
    if decoder(record):
        if name in {'start', 'end'}:
            code = _native_isize(emitter, f'({payload}).{name}')
            return emitter.coerce(Expression(code, 'int'), wanted, node)
        index, kind = {'encoding': (0, 'str'), 'object': (1, 'bytes'), 'reason': (4, 'str')}[name]
        value = f'({payload}).args.{index}.clone()'
        code = project(raw.fields[index], value, lambda current, code: f'({code}).clone()' if kind == current else 'unreachable!("validated decode argument")')
        return emitter.coerce(Expression(code, kind), wanted, node)
    if name == 'characters_written':
        raw_value = f'({payload}).written.filter(|count|*count!=-1)' if parsed_os(record) else 'None::<isize>'
        value = emitter.at(f'{raw_value}.ok_or_else(||"AttributeError: characters_written".to_owned())', node)
        return emitter.coerce(Expression(_native_isize(emitter, value), 'int'), wanted, node)
    index = {'errno': 0, 'strerror': 1, 'filename': 2, 'filename2': 4}[name]
    kinds = field_kinds(emitter.model, record, raw, name)
    none = lambda: emitter.coerce(Expression('()', 'none'), wanted, node)
    if kinds == ('none',):
        return none()
    loaded = emitter.coerce(Expression(f'({payload}).args.{index}.clone()', raw.fields[index]), wanted, node)
    if len(kinds) == 1:
        return loaded
    arguments = [Expression(f'({payload}).args.{i}.clone()', kind) for i, kind in enumerate(raw.fields)]
    return f'if {_filename_present(record, arguments, payload)}{{{loaded}}}else{{{none()}}}'


def _native_isize(emitter, value):
    return f'Int::from_i128(({value}) as i128)' if emitter.model.integer == 'bigint' else f'({value}) as NativeInt'
