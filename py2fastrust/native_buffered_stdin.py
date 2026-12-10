"""Canonical binary stdio methods sharing CPython-style read-ahead."""

from .native_types import EMPTY, EmptyType, NullableType, alternatives


METHODS = {
    'stdin_read1': 'read1',
    'stdin_peek': 'peek',
    'stdin_readinto': 'readinto',
}
MEMBERS = {name: tag for tag, name in METHODS.items()}


def _binding(operation, arguments, keywords):
    if keywords:
        return f'TypeError: BufferedReader.{operation}() takes no keyword arguments'
    count = len(arguments)
    if operation == 'readinto':
        if count != 1:
            return f'TypeError: BufferedReader.readinto() takes exactly one argument ({count} given)'
    elif count > 1:
        return f'TypeError: {operation} expected at most 1 argument, got {count}'
    return None


def analyze(model, plan, node, reader, arguments, keywords, factory):
    from .native_classes import Cell, ClassUnsupported, domain, shape
    from .native_index_protocol import guard_unimplemented_source_index
    from .native_memoryview import NONBUFFERS

    operation = METHODS[reader]
    if _binding(operation, arguments, keywords):
        model.exceptions.require(node)
        return factory(EMPTY)
    if operation == 'readinto':
        for kind in alternatives(shape(arguments[0])):
            if (kind is None or isinstance(kind, EmptyType)
                    or domain(kind) in NONBUFFERS | {'bytearray', 'memoryview', 'bytes', 'str'}):
                continue
            raise ClassUnsupported(node, 'stdin.buffer.readinto needs a writable bytearray or its contiguous byte memoryview; this exporter requires a different typed buffer adapter',
                                   types=(('destination', kind),), proof='native writable byte buffer')
    elif arguments:
        guard_unimplemented_source_index(model, node, arguments[0], f'stdin.buffer.{operation} size')
    model.native_buffered_stdin = True
    return factory('union', (Cell('none'), Cell('int'))) if operation == 'readinto' else factory('bytes')


def emit(emitter, node, reader, arguments, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_classes import Expression, domain
    from .native_index_conversion import ssize_index
    from .native_unions import project

    operation = METHODS[reader]
    error = _binding(operation, arguments, keywords)
    if error is not None:
        return _error(emitter, node, wanted, _string(error) + '.to_owned()')
    stream = 'class_scope.io.borrow_mut().input.reader'
    if operation == 'readinto':
        result = NullableType('int')

        def branch(kind, code):
            if isinstance(kind, EmptyType):
                return f'native_empty::<{emitter.rust_type(result)}>({code})'
            tag = domain(kind)
            if tag not in {'bytearray', 'memoryview'}:
                name = _type_name(emitter, Expression(code, kind), node)
                return _error(emitter, node, result, f'format!("TypeError: readinto() argument must be read-write bytes-like object, not {{}}",{name})').code
            owner, output = emitter.fresh(), emitter.fresh()
            if tag == 'memoryview':
                invalid_view = _string('TypeError: readinto() argument must be read-write bytes-like object, not memoryview')
                buffer = emitter.at(f'class_memoryview_owner(&({code})).map_err(|_|{invalid_view}.to_owned())', node)
            else:
                buffer = f'&({code})'
            read = emitter.at(f'{stream}.readinto(&mut {output}).map_err(StandardInputError::native_message)', node)
            return (f'{{let {owner}={buffer};let mut {output}={owner}.0.borrow_mut();'
                    f'({read}).map(class_from_usize)}}')

        target = arguments[0]
        code = project(target.kind, target.code, branch)
        return Expression(emitter.coerce(Expression(code, result), wanted, node), wanted)
    size = ssize_index(emitter, node, arguments[0]) if arguments else '-1_isize'
    if operation == 'read1':
        call = emitter.at(f'{stream}.read1({size}).map_err(StandardInputError::native_message)', node)
    else:
        read = emitter.at(f'{stream}.peek().map_err(StandardInputError::native_message)', node)
        call = f'{{let _={size};{read}}}' if arguments else read
    return Expression(emitter.coerce(Expression(call, 'bytes'), wanted, node), wanted)


def streaming_runtime(model, directory):
    source = directory.joinpath('streaming_io.rs').read_text(encoding='utf-8')
    if not getattr(model, 'native_buffered_stdin', False):
        return source
    # Keep the default stdin implementation for submissions using only the
    # established methods. This opt-in path needs access to the raw descriptor
    # to distinguish a single raw read from the existing read-ahead buffer.
    substitutions = {
        "std::io::StdinLock<'static>": 'NativeBufferedStdin',
        'std::io::stdin().lock()': 'NativeBufferedStdin::new()',
        'std::io::Read::read(&mut self.reader,&mut bytes)': 'self.reader.read_block(&mut bytes)',
        'self.reader.read(&mut out)': 'self.reader.read_raw(&mut out)',
        '        use std::io::Read;\n        let mut out=Vec::new();': '        let mut out=Vec::new();',
    }
    for original, replacement in substitutions.items():
        if source.count(original) != 1:
            raise ValueError(f'native buffered stdin adapter is missing runtime anchor {original!r}')
        source = source.replace(original, replacement, 1)
    return source + directory.joinpath('native_buffered_stdin.rs').read_text(encoding='utf-8')
