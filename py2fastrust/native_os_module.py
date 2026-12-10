"""``os.read`` and ``os.write`` on the standard file descriptors (Modules/posixmodule.c).

``os.read(0, n)`` performs one read of at most ``n`` bytes from standard input
and returns what that read obtained, as the system call does: fewer bytes
than requested when less is available, and ``b''`` at end of file. Buffered
input and raw reads share the descriptor offset; bytes retained by the
buffer remain available only through the buffered methods. ``os.write(1, data)`` writes to the standard output descriptor
immediately and ``os.write(2, data)`` to standard error; both return the
length written, as a complete write does. Like CPython writing to a pipe or
file, print output that is still buffered is written later, so the raw bytes
can precede it. Other descriptors are not lowered.
"""
import ast
from dataclasses import dataclass

NAMES = frozenset({'read', 'write'})
DESCRIPTORS = {'read': frozenset({0}), 'write': frozenset({1, 2})}


@dataclass
class OsCall:
    result: object
    error: str | None = None


class OsAdapter:
    NAMES = NAMES
    TYPES = frozenset()

    @staticmethod
    def member_type_name(name):
        return 'builtin_function_or_method'

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported, shape
        from .native_types import EMPTY, EmptyType, alternatives
        name = identity.name
        if keywords:
            return OsCall(factory(EMPTY), 'TypeError: posix.' + name + '() takes no keyword arguments')
        if len(positional) != 2:
            return OsCall(factory(EMPTY), f'TypeError: {name} expected 2 arguments, got {len(positional)}')
        arguments = node.args if isinstance(node, ast.Call) else ()
        descriptor = arguments[0] if len(arguments) == 2 and not any(isinstance(item, ast.Starred) for item in arguments) else None
        if not (isinstance(descriptor, ast.Constant) and type(descriptor.value) is int and descriptor.value in DESCRIPTORS[name]):
            raise ClassUnsupported(node, f'os.{name}() is implemented for the literal standard descriptor'
                                   + (' 0' if name == 'read' else 's 1 and 2') + '; other descriptors need the general file-descriptor table',
                                   proof='standard file descriptor')
        second = alternatives(shape(positional[1]))
        allowed = {'int', 'bool', 'int_bool'} if name == 'read' else {'bytes', 'bytearray'}
        from .native_classes import domain
        for kind in second:
            if kind is None or isinstance(kind, EmptyType) or domain(kind) in allowed:
                continue
            raise ClassUnsupported(node, f'os.{name}() is implemented for '
                                   + ('integer lengths' if name == 'read' else 'bytes data') + '; other argument types need their conversion protocols',
                                   types=(('argument', kind),), proof='os call argument type')
        if name == 'read':
            from .native_open_stdin import competing_reader
            competing_reader(model)
            model.native_buffered_stdin = True
        model.native_os_required = True
        return OsCall(factory('bytes' if name == 'read' else 'int'))

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native_classes import Expression, shape
        from .native import _string
        wanted = shape(record.result)
        if record.error:
            return Expression(emitter.at('Err::<' + emitter.rust_type(wanted) + ',String>(' + _string(record.error) + '.to_owned())', node), wanted)
        value = positional[1]
        if identity.name == 'read':
            number = emitter.number(value)
            length = ('(' + number + ').clone().normalized().to_i128()' if emitter.model.integer == 'bigint'
                      else 'Some((' + number + ') as i128)')
            return Expression(emitter.at('class_os_read(&class_scope,' + length + ')', node), wanted)
        descriptor = node.args[0].value
        from .native_classes import domain
        from .native_unions import project, union_kind

        def write(kind, code):
            # A bytearray buffer is exported for the duration of the write (os_write_impl takes a Py_buffer).
            data = f'&({code}).0.borrow()[..]' if domain(kind) == 'bytearray' else f'&({code})[..]'
            return emitter.at(f'class_os_write(&class_scope,{descriptor},{data})', node)
        written = project(value.kind, value.code, write) if union_kind(value.kind) else write(value.kind, value.code)
        if emitter.model.integer == 'bigint':
            written = 'Int::exact_small(' + written + ' as i128)'
        else:
            written = '(' + written + ' as NativeInt)'
        return Expression(written, wanted)


RUNTIME = r'''
fn class_os_read(scope:&ClassScope,length:Option<i128>)->Result<Vec<u8>,String> {
    let length=length.and_then(|value|isize::try_from(value).ok())
        .ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())?;
    if length<0{return Err("OSError: [Errno 22] Invalid argument".to_owned());}
    let mut io=scope.io.borrow_mut();
    io.input.read_once(length as usize).map_err(StandardInputError::native_message)
}

fn class_os_write(scope:&ClassScope,descriptor:i32,data:&[u8])->Result<usize,String> {
    use std::io::Write;
    let _=scope;
    if descriptor==1 {
        let mut stdout=std::io::stdout().lock();
        stdout.write_all(data).map_err(|error|format!("OSError: {error}"))?;
        stdout.flush().map_err(|error|format!("OSError: {error}"))?;
    } else {
        std::io::stderr().write_all(data).map_err(|error|format!("OSError: {error}"))?;
    }
    Ok(data.len())
}
'''


def runtime(model):
    return RUNTIME if getattr(model, 'native_os_required', False) else ''
