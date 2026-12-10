"""str.maketrans and str.translate with dictionary tables.

``str.maketrans(dict)`` copies the entries in dictionary order, replacing
one-character string keys with their code points; ``str.maketrans(x, y[, z])``
maps the characters of x to those of y (equal lengths) and those of z to
None. ``s.translate(table)`` looks up each code point: a missing key keeps
the character, None deletes it, a string is inserted and an integer becomes
that character after CPython's range check. CPython's messages are kept.
"""
import ast

KEYS = frozenset({'int', 'str'})
VALUES = frozenset({'int', 'bool', 'str', 'none'})


def _sites(model):
    if not hasattr(model, 'text_translate_sites'):model.text_translate_sites = {}
    return model.text_translate_sites


def _builtin_type(model, plan, node, environment):
    from .references import BuiltinIdentity
    if isinstance(node, ast.Name):
        identity = model.builtin_identity(plan, node, environment)
        if isinstance(identity, BuiltinIdentity):return identity.name
    return None


def analyze_call(model, plan, node, environment):
    from .native_classes import ClassUnsupported, Cell, shape, domain
    from .native_class_mappings import mapping_kind
    from .native_types import alternatives
    function = node.func
    if not isinstance(function, ast.Attribute) or function.attr not in ('maketrans', 'translate'):return None
    receiver = None
    builtin = _builtin_type(model, plan, function.value, environment)
    if function.attr == 'maketrans' and builtin in {'bytes', 'bytearray'}:
        return _analyze_bytes_maketrans(model, plan, node, environment, builtin, False)
    if function.attr != 'maketrans' or builtin != 'str':
        receiver = model.expression(plan, function.value, environment)
        tag = domain(shape(receiver))
        if tag is None and not model.final:return model.cell(plan, node)
        if tag in {'bytes', 'bytearray'} and function.attr == 'maketrans':
            return _analyze_bytes_maketrans(model, plan, node, environment, tag, True)
        if tag == 'bytes' and function.attr == 'translate':return _analyze_bytes(model, plan, node, environment)
        if tag != 'str':return None
    if node.keywords or any(isinstance(argument, ast.Starred) for argument in node.args):
        raise ClassUnsupported(node, 'str.' + function.attr + ' takes positional arguments only; this call shape needs the TypeError path', proof='text translation signature')
    values = [model.expression(plan, argument, environment) for argument in node.args]
    kinds = [shape(value) for value in values]
    if any(kind is None for kind in kinds) and not model.final:return model.cell(plan, node)
    key = (plan.index, id(node))
    if function.attr == 'translate':
        if len(values) != 1 or not mapping_kind(kinds[0]) or kinds[0].record.category != 'dict':
            raise ClassUnsupported(node, 'str.translate is implemented for one dictionary table; other tables need the __getitem__ protocol', types=(('table', kinds[0] if kinds else None),), proof='text translation table protocol')
        record = kinds[0].record
        for kind in alternatives(shape(record.value)):
            if kind not in VALUES:
                raise ClassUnsupported(node, 'str.translate table values must be str, int or None here; other values need the TypeError path', types=(('value', kind),), proof='text translation table values')
        _sites(model)[key] = ('translate', None, True)
        return model.cell(plan, node, 'str')
    if len(values) == 1:
        if not mapping_kind(kinds[0]) or kinds[0].record.category != 'dict':
            raise ClassUnsupported(node, 'str.maketrans with one argument is implemented for dictionaries; other arguments need the TypeError path', types=(('argument', kinds[0]),), proof='maketrans argument protocol')
        source = kinds[0].record
        if any(kind not in KEYS for kind in alternatives(shape(source.key))):
            raise ClassUnsupported(node, 'str.maketrans keys must be str or int here; bool and other keys need their own conversion or TypeError path', types=(('key', shape(source.key)),), proof='maketrans key protocol')
        record = model.mappings.record(plan, node, 'dict', 'maketrans')
        model.mappings.contribute_key(record, Cell('int'), node)
        model.contribute(record.value, source.value, node)
    elif len(values) in (2, 3):
        if any(kind != 'str' for kind in kinds):
            raise ClassUnsupported(node, 'str.maketrans with several arguments is implemented for str arguments; other types need the TypeError path', types=tuple(('argument ' + str(index + 1), kind) for index, kind in enumerate(kinds)), proof='maketrans argument protocol')
        record = model.mappings.record(plan, node, 'dict', 'maketrans')
        model.mappings.contribute_key(record, Cell('int'), node)
        model.contribute(record.value, Cell('int'), node)
        if len(values) == 3:model.contribute(record.value, Cell('none'), node)
    else:
        raise ClassUnsupported(node, 'str.maketrans takes one to three arguments; this call needs the TypeError path', proof='maketrans signature')
    _sites(model)[key] = ('maketrans', record, receiver is not None)
    return model.cell(plan, node, record.kind)


def _code_point(emitter, character):
    if emitter.model.integer == 'bigint':return 'Int::from_i128((' + character + ') as i128)'
    return '((' + character + ') as u32 as NativeInt)'


def emit_call(emitter, node):
    from .native_classes import Expression, shape
    from .native_unions import project
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site is None:return None
    method, record, evaluated = site
    setup = ''
    receiver = None
    if evaluated:
        # A str instance receiver is evaluated; the builtin str type name is not.
        before, receiver = emitter.capture(emitter.expression(node.func.value))
        setup += before
        if method in {'maketrans', 'bytes_maketrans'}:setup += 'let _=' + receiver.code + ';'
    arguments = []
    for argument in list(node.args) + [keyword.value for keyword in node.keywords]:
        before, value = emitter.capture(emitter.expression(argument))
        setup += before
        arguments.append(value)
    if method == 'bytes_maketrans':
        result = _emit_bytes_maketrans(emitter, node, arguments, record)
        return Expression('{' + setup + result.code + '}', result.kind)
    if method == 'bytes_translate':return Expression('{' + setup + _translate_bytes(emitter, node, receiver, arguments, record) + '}', 'bytes')
    if method == 'translate':return Expression('{' + setup + _translate(emitter, node, receiver, arguments[0]) + '}', 'str')
    wanted = emitter.kind(node)
    record.emitted = True
    owner = emitter.fresh()
    mappings = emitter.model.mappings
    code = 'let ' + owner + '=' + mappings._new(emitter, record) + ';'
    target = Expression(owner, wanted)
    if len(arguments) == 1:
        source = arguments[0]
        old = source.kind.record
        stable, key, value, read = (emitter.fresh() for _ in range(4))
        stored = Expression(value + '.clone()', shape(old.value))

        def entry(kind, text):
            if kind == 'int':return mappings._set(emitter, node, target, Expression('(' + text + ').clone()', 'int'), stored)
            character, rest = emitter.fresh(), emitter.fresh()
            failure = emitter.at('Err::<(),String>("ValueError: string keys in translatetable must be of length 1".to_owned())', node)
            converted = Expression(_code_point(emitter, character), 'int')
            return ('{let mut ' + rest + '=(' + text + ').as_str().chars();match (' + rest + '.next(),' + rest + '.next()){(Some(' + character + '),None)=>{'
                    + mappings._set(emitter, node, target, converted, stored) + '}_=>{' + failure + ';}}}')
        body = project(shape(old.key), key, entry)
        code += ('{let ' + stable + '=(' + source.code + ').clone();let ' + read + '=' + stable + '.borrow();for (' + key + ',' + value + ') in '
                 + read + '.entries.iter(){' + body + '}}')
    else:
        first, second = (emitter.fresh() for _ in range(2))
        failure = emitter.at('Err::<(),String>("ValueError: the first two maketrans arguments must have equal length".to_owned())', node)
        x, y = emitter.fresh(), emitter.fresh()
        code += ('{let ' + first + ':Vec<char>=(' + arguments[0].code + ').as_str().chars().collect();let ' + second + ':Vec<char>=(' + arguments[1].code + ').as_str().chars().collect();'
                 'if ' + first + '.len()!=' + second + '.len(){' + failure + ';}'
                 'for (' + x + ',' + y + ') in ' + first + '.iter().zip(' + second + '.iter()){'
                 + mappings._set(emitter, node, target, Expression(_code_point(emitter, '*' + x), 'int'), Expression(_code_point(emitter, '*' + y), 'int')) + '}}')
        if len(arguments) == 3:
            z = emitter.fresh()
            code += ('for ' + z + ' in (' + arguments[2].code + ').as_str().chars(){'
                     + mappings._set(emitter, node, target, Expression(_code_point(emitter, z), 'int'), Expression('()', 'none')) + '}')
    return Expression('{' + setup + code + owner + '}', wanted)


def _translate(emitter, node, receiver, table):
    from .native_classes import Expression, shape
    from .native_unions import project
    from .native_class_mappings import query_canonical
    record = table.kind.record
    text, owner, out, character, found, value, canonical_name = (emitter.fresh() for _ in range(7))
    key = Expression(_code_point(emitter, character), 'int')
    query = query_canonical(emitter, key, shape(record.key))
    outside = emitter.at('Err::<(),String>("ValueError: character mapping must be in range(0x110000)".to_owned())', node)
    surrogate = emitter.at('Err::<(),String>("NotImplementedError: native text cannot hold a lone surrogate code point from str.translate()".to_owned())', node)

    def mapped(kind, code):
        if kind == 'none':return '{}'
        if kind == 'str':return '{' + out + '.push_str((' + code + ').as_str());}'
        number = emitter.number(Expression('(' + code + ').clone()', kind))
        wide = number + '.to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
        point, char = emitter.fresh(), emitter.fresh()
        return ('{match ' + wide + '.filter(|' + point + '|(0..=0x10FFFF).contains(' + point + ')){None=>{' + outside + ';}Some(' + point + ')=>match char::from_u32(' + point
                + ' as u32){Some(' + char + ')=>' + out + '.push(' + char + '),None=>{' + surrogate + ';}}}}')
    body = project(shape(record.value), value, mapped)
    return ('let ' + text + '=(' + receiver.code + ').clone();let ' + owner + '=(' + table.code + ').clone();let mut ' + out + '=String::with_capacity(' + text + '.as_str().len());'
            'for ' + character + ' in ' + text + '.as_str().chars(){let ' + found + '=match ' + query + '{Some(' + canonical_name + ')=>' + owner + '.borrow().get(&' + canonical_name + ').cloned(),None=>None};'
            'match ' + found + '{None=>' + out + '.push(' + character + '),Some(' + value + ')=>{' + body + '}}}let ' + text + '=NativeText::from(' + out + ');' + text)


def _analyze_bytes(model, plan, node, environment):
    """bytes.translate(table[, delete]) with a None or bytes table (Objects/bytesobject.c)."""
    from .native_classes import ClassUnsupported, shape
    arguments = list(node.args)
    names = [keyword.arg for keyword in node.keywords]
    if any(isinstance(argument, ast.Starred) for argument in arguments) or None in names or not set(names) <= {'delete'} or not 1 <= len(arguments) + len(names) <= 2 or not arguments:
        raise ClassUnsupported(node, 'bytes.translate takes a table and an optional delete argument; other call shapes need the TypeError path', proof='bytes translation signature')
    values = arguments + [keyword.value for keyword in node.keywords]
    kinds = [shape(model.expression(plan, value, environment)) for value in values]
    if any(kind is None for kind in kinds):
        if not model.final:return model.cell(plan, node)
    if kinds[0] not in ('none', 'bytes') or (len(kinds) == 2 and kinds[1] != 'bytes'):
        raise ClassUnsupported(node, 'bytes.translate is implemented for a None or bytes table and bytes deletions; other buffers need their conversion protocol', types=tuple(('argument ' + str(index + 1), kind) for index, kind in enumerate(kinds)), proof='bytes translation arguments')
    _sites(model)[(plan.index, id(node))] = ('bytes_translate', tuple(kinds), True)
    return model.cell(plan, node, 'bytes')


def _translate_bytes(emitter, node, receiver, arguments, kinds):
    data, out, table, delete, byte = (emitter.fresh() for _ in range(5))
    code = 'let ' + data + '=(' + receiver.code + ').clone();'
    if kinds[0] == 'bytes':
        failure = emitter.at('Err::<(),String>("ValueError: translation table must be 256 characters long".to_owned())', node)
        code += 'let ' + table + '=(' + arguments[0].code + ').clone();if ' + table + '.len()!=256{' + failure + ';}'
    else:
        code += 'let _=' + arguments[0].code + ';'
    code += 'let mut ' + delete + '=[false;256];'
    if len(arguments) == 2:
        code += 'for ' + byte + ' in (' + arguments[1].code + ').iter(){' + delete + '[*' + byte + ' as usize]=true;}'
    mapped = (table + '[*' + byte + ' as usize]') if kinds[0] == 'bytes' else '*' + byte
    code += ('let ' + out + ':Vec<u8>=' + data + '.iter().filter(|' + byte + '|!' + delete + '[**' + byte + ' as usize]).map(|' + byte + '|' + mapped + ').collect();' + out)
    return code


def _analyze_bytes_maketrans(model, plan, node, environment, owner, evaluated):
    from .native_classes import ClassUnsupported, domain, shape
    from .native_types import EMPTY
    if any(isinstance(argument, ast.Starred) for argument in node.args) or any(
            keyword.arg is None for keyword in node.keywords):
        raise ClassUnsupported(node, owner + '.maketrans needs a typed expansion of *args or **kwargs',
                               proof='bytes maketrans expanded arguments')
    kinds = [shape(model.expression(plan, argument, environment))
             for argument in [*node.args, *(keyword.value for keyword in node.keywords)]]
    if any(kind is None for kind in kinds) and not model.final:return model.cell(plan, node)
    failure = None
    if node.keywords:
        failure = f'TypeError: {owner}.maketrans() takes no keyword arguments'
    elif len(kinds) != 2:
        failure = f'TypeError: maketrans expected 2 arguments, got {len(kinds)}'
    else:
        for index, kind in enumerate(kinds):
            if domain(kind) in {'bytes', 'bytearray'}:continue
            if domain(kind) in {'none', 'bool', 'int', 'int_bool', 'float', 'complex', 'str',
                                'list', 'tuple', 'tuple_sequence'}:
                failure = index
                break
            raise ClassUnsupported(node, owner + '.maketrans supports bytes and bytearray inputs; '
                                   'this argument needs its buffer-export protocol',
                                   types=((f'argument {index + 1}', kind),), proof='bytes maketrans buffer')
    _sites(model)[plan.index, id(node)] = ('bytes_maketrans', failure, evaluated)
    return model.cell(plan, node, 'bytes' if failure is None else EMPTY)


def _emit_bytes_maketrans(emitter, node, arguments, failure):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_classes import Expression
    wanted = emitter.kind(node)
    if failure is not None:
        if isinstance(failure, int):
            name = _type_name(emitter, arguments[failure], node)
            message = f"""format!("TypeError: a bytes-like object is required, not '{{}}'",{name})"""
        else:
            message = _string(failure) + '.to_owned()'
        return _error(emitter, node, wanted, message)
    captures = []
    raw = []
    for value in arguments:
        if value.kind == 'bytes':
            raw.append(value.code)
        else:
            borrowed = emitter.fresh()
            captures.append(f'let {borrowed}={value.code}.0.borrow();')
            raw.append(borrowed)
    left, right, table, source, target = (emitter.fresh() for _ in range(5))
    unequal = _error(emitter, node, wanted, _string('ValueError: maketrans arguments must have same length') + '.to_owned()')
    code = (f'let {left}=({raw[0]}).as_slice();let {right}=({raw[1]}).as_slice();'
            f'if {left}.len()!={right}.len(){{{unequal.code};}}'
            f'let mut {table}:Vec<u8>=(0..=255).collect();'
            f'for (&{source},&{target}) in {left}.iter().zip({right}){{'
            f'{table}[{source} as usize]={target};}}{table}')
    return Expression(''.join(captures) + code, 'bytes')
