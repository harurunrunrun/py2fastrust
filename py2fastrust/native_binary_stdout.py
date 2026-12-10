"""Canonical byte writes to the buffer beneath native text output."""

CALLABLES = frozenset({'write_binary_stdout', 'flush_binary_stdout'})


def _binding(identity, arguments, keywords):
    writing = identity == 'write_binary_stdout'
    name = 'write' if writing else 'flush'
    if keywords:
        return f'TypeError: BufferedWriter.{name}() takes no keyword arguments'
    count = len(arguments)
    if writing and count != 1:
        return f'TypeError: BufferedWriter.write() takes exactly one argument ({count} given)'
    if not writing and count != 0:
        return f'TypeError: BufferedWriter.flush() takes no arguments ({count} given)'
    return None


def analyze(model, node, identity, arguments, keywords, factory):
    from .native_classes import ClassUnsupported, domain, shape
    from .native_memoryview import NONBUFFERS
    from .native_types import EMPTY, EmptyType, alternatives

    if _binding(identity, arguments, keywords):
        model.exceptions.require(node)
        return factory(EMPTY)
    model.native_binary_stdout = True
    if identity == 'flush_binary_stdout':
        return factory('none')
    for part in alternatives(shape(arguments[0])):
        if part is None or isinstance(part, EmptyType) or domain(part) in NONBUFFERS | {'bytes', 'bytearray', 'str'}:
            continue
        raise ClassUnsupported(node,'binary stdout needs a typed contiguous byte buffer export; bytes and bytearray are supported',
                               types=(('value', part),), proof='buffered stdout byte view')
    return factory('int')


def emit(emitter, node, identity, arguments, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_classes import Expression, domain
    from .native_types import EmptyType
    from .native_unions import project

    error = _binding(identity, arguments, keywords)
    if error is not None:
        return _error(emitter,node,wanted,_string(error)+'.to_owned()')
    stream = 'class_scope.io.borrow_mut().output'
    if identity == 'flush_binary_stdout':
        return emitter.encoded(emitter.at(f'{stream}.flush_binary()',node),'none',wanted,node)

    def write(kind, code):
        if isinstance(kind, EmptyType):
            return f'native_empty::<{emitter.rust_type(wanted)}>({code})'
        name = domain(kind)
        if name not in {'bytes', 'bytearray'}:
            actual = _type_name(emitter, Expression(code,kind),node)
            return _error(emitter,node,wanted,
                          f"format!(\"TypeError: a bytes-like object is required, not '{{}}'\",{actual})").code
        borrow = f'&({code}).0.borrow()[..]' if name == 'bytearray' else f'&({code})[..]'
        count = emitter.at(f'{stream}.write_binary({borrow})',node)
        if name == 'bytearray':
            held = emitter.fresh()
            count = f'{{let {held}={count};{held}}}'
        return emitter.coerce(Expression(f'class_from_usize({count})','int'),wanted,node)

    value=arguments[0]
    return Expression(project(value.kind,value.code,write),wanted)


def runtime(source, model, directory):
    if not getattr(model, 'native_binary_stdout', False):
        return source
    source = source.replace('output: String, error: String', 'output: ClassOutput, error: String', 1)
    source = source.replace('output:String::new(),error:String::new()', 'output:ClassOutput::new(),error:String::new()', 1)
    start = source.index('fn native_flush_output(output:&mut String)')
    end = source.index('#[inline]\nfn native_flush_terminal_output', start)
    source = source[:start] + 'fn native_flush_output(output:&mut ClassOutput)->Result<(),String>{output.flush()}\n\n' + source[end:]
    for name in ('native_flush_terminal_output','native_write_output'):
        source = source.replace(f'fn {name}(output:&mut String', f'fn {name}(output:&mut ClassOutput', 1)
    source = source.replace('    output.push_str(text);\n    if native_stdout_line_buffered()', '    output.write_text(text)?;\n    if native_stdout_line_buffered()', 1)
    final = 'native_flush_output(&mut scope.io.borrow_mut().output).unwrap();'
    boundary = 'std::io::stdout().write_all(scope.io.borrow().output.as_bytes()).unwrap();'
    atexit = '{let output=std::mem::take(&mut scope.io.borrow_mut().output);std::io::stdout().write_all(output.as_bytes()).unwrap();}'
    assert boundary in source or atexit in source or final in source
    source=source.replace(boundary,final).replace(atexit,final)
    return source+'\n'+directory.joinpath('native_binary_stdout.rs').read_text(encoding='utf-8')
