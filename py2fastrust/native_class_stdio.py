"""Typed calls to captured, canonical standard-input readers.

Reader tags originate from proved stdin attributes, never a source spelling.
The callable and arguments have already been evaluated by each caller.
"""

from .native_class_stdout import CALLABLES as OUTPUT_CALLABLES
from .native_buffered_stdin import MEMBERS as BINARY_MEMBERS, METHODS as BINARY_METHODS

READERS = {
    'reader_text': (False, True),
    'reader_bytes': (True, True),
    'read_text': (False, False),
    'read_bytes': (True, False),
}
CALLABLES = frozenset(READERS) | OUTPUT_CALLABLES | BINARY_METHODS.keys()


def _imports(model, node):
    import ast
    if (isinstance(node, ast.ImportFrom) and node.module == 'sys' and not node.level
            and 'sys' in model.trusted_imports and all(alias.name in {'stdin', 'stdout'} for alias in node.names)):
        return node.names
    return None


def import_statement(model, plan, node, environment):
    aliases = _imports(model, node)
    if aliases is None:
        return False
    from .native_classes import Cell
    for alias in aliases:
        model.bind_name(plan, alias, Cell(alias.name), environment)
    model.namespace.import_event(plan, node, environment)
    return True


def emit_import(emitter, node):
    aliases = _imports(emitter.model, node)
    if aliases is None:
        return None
    from .native_classes import Expression
    from .native_globals_view import store
    return ''.join(emitter.assign_name(alias, Expression('()', alias.name)) + store(emitter, alias)
                   for alias in aliases)


def member(receiver, name):
    from .native_class_stdout import member as output_member
    output = output_member(receiver, name)
    if output is not None:
        return output
    if receiver == 'stdin_buffer' and name in BINARY_MEMBERS:
        return BINARY_MEMBERS[name]
    if receiver not in {'stdin', 'stdin_buffer'} or name not in {'read', 'readline'}:
        return None
    return ('reader_' if name == 'readline' else 'read_') + ('bytes' if receiver == 'stdin_buffer' else 'text')


def _binding(node, reader, arguments, keywords):
    from .native_classes import ClassUnsupported
    if len(arguments) > 1 or keywords:
        raise ClassUnsupported(node, 'this canonical standard-input reader accepts at most one positional size argument; native reader keyword/invalid-arity call errors are not implemented',
                               types=(('reader', reader),), proof='standard-input reader argument binding')


def analyze(model, plan, node, reader, arguments, keywords, *, factory=None):
    if reader in OUTPUT_CALLABLES:
        from .native_class_stdout import analyze as analyze_output
        return analyze_output(model, plan, node, reader, arguments, keywords, factory=factory)
    if reader not in READERS and reader not in BINARY_METHODS:
        return None
    from .native_open_stdin import competing_reader
    competing_reader(model)
    cell = (lambda *value: model.cell(plan, node, *value)) if factory is None else factory
    if reader in BINARY_METHODS:
        from .native_buffered_stdin import analyze as analyze_binary_reader
        return analyze_binary_reader(model, plan, node, reader, arguments, keywords, cell)
    from .native_classes import ClassUnsupported, domain, shape
    from .native_types import alternatives
    _binding(node, reader, arguments, keywords)
    if arguments:
        for kind in alternatives(shape(arguments[0])):
            if domain(kind) == 'object':
                raise ClassUnsupported(node, 'this read size requires the user-defined __index__ protocol; the native standard-input adapter currently accepts builtin integers, booleans and the reader-specific None default',
                                       types=(('size', kind),), proof='standard-input size index protocol')
    return cell('bytes' if READERS[reader][0] else 'str')


def emit(emitter, node, reader, arguments, keywords, wanted):
    if reader in OUTPUT_CALLABLES:
        from .native_class_stdout import emit as emit_output
        return emit_output(emitter, node, reader, arguments, keywords, wanted)
    if reader in BINARY_METHODS:
        from .native_buffered_stdin import emit as emit_binary_reader
        return emit_binary_reader(emitter, node, reader, arguments, keywords, wanted)
    if reader not in READERS:
        return None
    from .native_classes import Expression, domain
    from .native_class_builtins import _type_name
    from .native_unions import project, union_kind
    _binding(node, reader, arguments, keywords)
    binary, line = READERS[reader]
    kind = 'bytes' if binary else 'str'
    if not arguments:
        call = (f'class_read_bytes(&class_scope,{str(line).lower()})' if binary else
                f'class_read_text(&class_scope,{str(line).lower()},false)')
        code = emitter.at(call, node)
    else:
        def size(kind, code):
            tag = domain(kind)
            if tag == 'none' and (binary or not line):
                return 'None'
            if tag not in {'int', 'bool', 'int_bool'}:
                name = _type_name(emitter, Expression(code, kind), node)
                # TextIOWrapper.readline uses PyNumber_AsSsize_t; the other readers use
                # _Py_convert_optional_to_ssize_t.
                template = ("'{}' object cannot be interpreted as an integer" if line and not binary else
                            "argument should be integer or None, not '{}'")
                failure = 'format!("TypeError: ' + template.replace("'", "\\'") + '",' + name + ')'
                return emitter.at('Err::<Option<usize>,String>(' + failure + ')', node)
            number = emitter.number(Expression(code, kind))
            wide = '(' + number + ').to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
            # TextIOWrapper.readline converts its size with PyLong_AsSsize_t; the others use __index__ sizes.
            overflow = ('"OverflowError: Python int too large to convert to C ssize_t".to_owned()' if line and not binary else
                        '"OverflowError: cannot fit \'int\' into an index-sized integer".to_owned()')
            converted = wide + '.and_then(|value|isize::try_from(value).ok()).ok_or_else(||' + overflow + ')'
            value = emitter.fresh()
            negative = ''
            if binary and not line:
                negative = 'if ' + value + '< -1{return Err("ValueError: read length must be non-negative or -1".to_owned());}'
            count = '(||->Result<Option<usize>,String>{let ' + value + '=' + converted + '?;' + negative
            count += 'Ok(if ' + value + '<0{None}else{Some(' + value + ' as usize)})})()'
            return emitter.at(count, node)

        argument = arguments[0]
        count = (project(argument.kind, argument.code, size) if union_kind(argument.kind) else
                 size(argument.kind, argument.code))
        count_name, io = emitter.fresh(), emitter.fresh()
        setup = 'let ' + count_name + ':Option<usize>=' + count + ';'
        if binary:
            call = '{let mut ' + io + '=class_scope.io.borrow_mut();' + io + '.input.read_binary(' + count_name + ',' + str(line).lower() + ').map_err(StandardInputError::native_message)}'
        else:
            text = emitter.fresh()
            call = '{let mut ' + io + '=class_scope.io.borrow_mut();let mut ' + text + '=String::new();'
            call += io + '.input.read_text_into(&mut ' + text + ',' + count_name + ',' + str(line).lower() + ').map(|()|' + text + ').map_err(StandardInputError::native_message)}'
        code = '{' + setup + emitter.at(call, node) + '}'
    if kind == 'str':
        code = 'NativeText::from(' + code + ')'
    return Expression(emitter.coerce(Expression(code, kind), wanted, node), wanted)


def _lines_receiver(kind, node):
    import ast
    from .native_classes import domain
    if not isinstance(node.func, ast.Attribute) or node.func.attr != 'readlines':
        return None
    tag = domain(kind)
    return tag if tag in {'stdin', 'stdin_buffer'} else None


def analyze_lines(model, plan, node, receiver, arguments, keywords):
    """sys.stdin.readlines() and sys.stdin.buffer.readlines(): readline() until end of file."""
    from .native_classes import Cell, ClassUnsupported, shape
    tag = _lines_receiver(shape(receiver), node)
    if tag is None:
        return None
    from .native_open_stdin import competing_reader
    competing_reader(model)
    if keywords or len(arguments) > 1:
        raise ClassUnsupported(node, 'this readlines() binding is not implemented; an optional positional size hint is',
                               proof='standard-input readlines hint protocol')
    if arguments:
        from .native_types import alternatives
        from .native_classes import domain
        if any(domain(kind) == 'object' for kind in alternatives(shape(arguments[0])) or ()):
            raise ClassUnsupported(node, 'a readlines() hint object needs its __index__ conversion; int, bool and None hints are implemented',
                                   proof='standard-input readlines hint protocol')
    element = model.cell(plan, node, identity=('stdin_readlines_element',))
    model.contribute(element, Cell('bytes' if tag == 'stdin_buffer' else 'str'), node)
    return model.cell(plan, node, 'list', (element,))


def _hint(emitter, node, value):
    """_Py_convert_optional_to_ssize_t: None is -1; ints must fit Py_ssize_t."""
    from .native_classes import Expression
    from .native_unions import project, union_kind
    from .native_class_builtins import _type_name
    if union_kind(value.kind):
        return project(value.kind, value.code, lambda kind, code: _hint(emitter, node, Expression(code, kind)))
    if value.kind == 'none':
        return '-1_i128'
    if value.kind in {'int', 'bool', 'int_bool'}:
        number = emitter.number(value)
        wide = '(' + number + ').to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
        return emitter.at(wide + '.filter(|value|isize::try_from(*value).is_ok()).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())', node)
    message = 'format!("TypeError: argument should be integer or None, not \'{}\'",' + _type_name(emitter, value, node) + ')'
    return emitter.at('Err::<i128,String>(' + message + ')', node)


def emit_lines(emitter, node, receiver, wanted, arguments=()):
    """IOBase.readlines: each line is kept; a positive hint stops once a line exceeds hint - length."""
    from .native_classes import Expression
    tag = _lines_receiver(receiver.kind, node)
    if tag is None:
        return None
    binary = tag == 'stdin_buffer'
    read = emitter.at('class_read_bytes(&class_scope,true)' if binary else 'class_read_text(&class_scope,true,false)', node)
    line, values, hint, total, size = (emitter.fresh() for _ in range(5))
    item = Expression(line + '.clone()' if binary else 'NativeText::from(' + line + '.clone())', 'bytes' if binary else 'str')
    converted = emitter.coerce(item, wanted.element, node)
    setup = 'let ' + hint + ':i128=' + (_hint(emitter, node, arguments[0]) if arguments else '-1_i128') + ';let mut ' + total + ':i128=0;'
    measure = line + '.len()' if binary or emitter.model.string_mode == 'ascii' else line + '.chars().count()'
    code = ('{' + setup + 'let mut ' + values + '=Vec::<' + emitter.rust_type(wanted.element) + '>::new();loop{let ' + line + '=' + read
            + ';if ' + line + '.is_empty(){break;}' + values + '.push(' + converted + ');'
            + 'if ' + hint + '>0{let ' + size + '=' + measure + ' as i128;if ' + size + '>' + hint + '-' + total + '{break;}' + total + '+=' + size + ';}}'
            + 'class_list(' + values + ')}')
    return Expression(code, wanted)
