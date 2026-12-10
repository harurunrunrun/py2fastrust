"""printf-style ``literal % values`` lowered onto canonical format specifications.

Only a literal format string is admitted; its directives are parsed at compile
time. Each directive maps to the format() mini-language with the same printf
meaning (explicit right alignment for text, sign-aware zero padding, ``#``
alternate forms, text precision as truncation). Argument count errors and
operand type errors keep CPython's TypeError messages. Integer directives
accept starred width and precision from the original percent operands.
"""
import ast
import re

DIRECTIVE = re.compile(r'(?P<flags>[-+ 0#]*)(?P<width>\*|[0-9]*)(?:\.(?P<precision>\*|[0-9]*))?[hlL]?(?P<type>.)', re.S)
INTEGER = {'d', 'i', 'u', 'x', 'X', 'o'}
REAL = {'e', 'E', 'f', 'F', 'g', 'G'}
TEXT = {'s', 'r', 'a'}
CHARACTER = 'c'


def _mapping_key(text, start):
    depth = 1
    for position in range(start + 1, len(text)):
        if text[position] == '(':
            depth += 1
        elif text[position] == ')':
            depth -= 1
            if depth == 0:
                return text[start + 1:position], position + 1
    return None


def parse(text):
    """Literal runs and directives, or a reason this format is not admitted."""
    pieces, position = [], 0
    while True:
        start = text.find('%', position)
        if start < 0:
            pieces.append(text[position:])
            return pieces, None
        pieces.append(text[position:start])
        key = None
        modifier = start + 1
        if text[modifier:modifier + 1] == '(':
            matching = _mapping_key(text, modifier)
            if matching is None:
                return None, 'an incomplete mapping key'
            key, modifier = matching
        match = DIRECTIVE.match(text, modifier)
        if match is None or match.group('type') == '*':
            return None, 'an incomplete directive'
        kind = match.group('type')
        if kind == '%' and key is None and match.end() - start == 2:
            pieces.append('%')
        elif kind in INTEGER | REAL | TEXT | {CHARACTER}:
            piece = match.groupdict()
            if _arity(piece)>1 and kind not in INTEGER:
                return None, 'starred width or precision on a non-integer conversion'
            if key is not None:
                piece['key'] = key
            pieces.append(piece)
        else:
            return None, f'the %{kind} conversion'
        position = match.end()


def _arity(directive):
    return 1 + (directive['width']=='*') + (directive['precision']=='*')


def specification(directive):
    flags, width, precision, kind = directive['flags'], directive['width'], directive['precision'], directive['type']
    text = kind in TEXT or kind == CHARACTER
    spec = ''
    if '-' in flags:
        spec += '<'
    elif text:
        spec += '>'
    if not text:
        spec += '+' if '+' in flags else ' ' if ' ' in flags else ''
        spec += '#' if '#' in flags and kind in {'x', 'X', 'o'} | REAL else ''
        if '0' in flags and '-' not in flags:
            spec += '0'
    spec += width
    if precision is not None and kind != CHARACTER:
        spec += '.' + (precision or '0')
    if not text:
        spec += {'i': 'd', 'u': 'd'}.get(kind, kind)
    return spec


def _format_string(node):
    return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant) and isinstance(node.left.value, str)


def _format_bytes(node):
    """An ASCII bytes template whose directives are all numeric (bytes_format shares their text)."""
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant) and isinstance(node.left.value, bytes)):
        return False
    if any(byte >= 128 for byte in node.left.value):return False
    pieces, reason = parse(node.left.value.decode('ascii'))
    return pieces is not None and all(piece['type'] in INTEGER | REAL and 'key' not in piece for piece in pieces if isinstance(piece, dict))


def requires_frames(unit):
    return any(_format_string(node) or _format_bytes(node) for node in ast.walk(unit.tree))


def guard_source_index(model, node, value):
    from .native_index_protocol import guard_unimplemented_source_index

    if _format_string(node) or _format_bytes(node):
        template = node.left.value
        if isinstance(template, bytes):
            template = template.decode('ascii')
        pieces, _ = parse(template)
        if pieces is not None and all(isinstance(piece, str) or piece['type'] in TEXT for piece in pieces):
            return
    guard_unimplemented_source_index(model,node,value,'numeric percent formatting')


def analyze(model, plan, node, operator, left, right, identity, environment):
    from .native_classes import ClassUnsupported, shape
    if _format_bytes(node):
        kind = shape(right)
        if kind is None:
            return model.cell(plan, node, identity=identity) if not model.final else None
        pieces, _ = parse(node.left.value.decode('ascii'))
        _analyze_display(model, plan, node, right, [piece for piece in pieces if isinstance(piece, dict)], environment)
        return model.cell(plan, node, 'bytes', identity=identity)
    if not _format_string(node):
        return None
    pieces, reason = parse(node.left.value)
    if pieces is None:
        raise ClassUnsupported(node, 'this printf-style format uses ' + reason + '; starred width and precision are supported on integer directives',
                               proof='printf-style format directive protocol')
    kind = shape(right)
    if kind is None:
        return model.cell(plan, node, identity=identity) if not model.final else None
    directives = [piece for piece in pieces if isinstance(piece, dict)]
    if any('key' in directive for directive in directives):
        from .native_class_mappings import mapping_kind
        from .native_types import alternatives
        if not all(mapping_kind(part) and part.record.category == 'dict' and part.record.flavor == 'dict'
                   for part in alternatives(kind)):
            raise ClassUnsupported(node, 'named printf-style format directives require a native builtin dictionary; other subscript protocols are not implemented',
                                   types=(('right', kind),), proof='percent-format mapping key lookup')
        model.exceptions.require(node)
    _analyze_display(model, plan, node, right, directives, environment)
    return model.cell(plan, node, 'str', identity=identity)


def _analyze_display(model, plan, node, right, directives, environment):
    from .native_classes import shape
    from .native_source_display import analyze
    from .native_types import TupleSequenceType, TupleType, alternatives

    kind = shape(right)
    named = any('key' in directive for directive in directives)
    offset = 0
    for index, directive in enumerate(directives):
        arguments = _arity(directive)
        value_index = offset + arguments - 1
        offset += arguments
        presentation = directive['type']
        if 'key' in directive:
            values = (part.record.value for part in alternatives(kind)) if arguments==1 else ()
        elif named:
            values = (right,) if index==0 and arguments==1 else ()
        elif isinstance(kind, TupleSequenceType):
            values = (right.root().args[0],)
        elif isinstance(kind, TupleType):
            values = right.root().args[value_index:value_index + 1]
        else:
            values = (right,) if value_index==0 else ()
        for value in values:
            if presentation in TEXT:
                analyze(model, plan, node, value, environment, representation=presentation != 's')
            else:
                from .native_index_protocol import guard_unimplemented_source_index
                guard_unimplemented_source_index(model,node,value,'numeric percent formatting')


def _directive(emitter, node, directive, value, dimensions=None):
    from .native_classes import Expression, domain
    from .native_formatting import conversion, format_value
    from .native_class_builtins import _error, _type_name
    from .native_unions import project, union_kind
    from .native_types import EmptyType
    if isinstance(value.kind, EmptyType):
        return Expression(f'native_empty::<NativeText>({value.code})', 'str')
    if union_kind(value.kind):
        return Expression(project(value.kind, value.code, lambda kind, code:
            _directive(emitter,node,directive,Expression(f'({code}).clone()',kind),dimensions).code), 'str')
    kind = directive['type']
    spec = specification(directive) if dimensions is None else ''
    tag = domain(value.kind)
    from .native import _string
    literal = Expression('NativeText::from(' + _string(spec) + ')', 'str', spec)
    if kind in TEXT:
        shown = conversion(emitter, node, value, {'s': 115, 'r': 114, 'a': 97}[kind])
        return format_value(emitter, node, shown, literal)
    if kind == CHARACTER:
        return format_value(emitter, node, _character(emitter, node, value, tag), literal)
    numeric = {'int', 'bool', 'int_bool', 'float'}
    if tag not in numeric:
        name = _type_name(emitter, value, node)
        need = 'a real number' if kind in REAL or kind in {'d', 'i', 'u'} else 'an integer'
        return _error(emitter, node, 'str', f'format!("TypeError: %{kind} format: {need} is required, not {{}}",{name})')
    if kind in INTEGER and tag == 'float':
        if kind in {'x', 'X', 'o'}:
            return _error(emitter, node, 'str', f'"TypeError: %{kind} format: an integer is required, not float".to_owned()')
        operation = 'Int::from_f64' if emitter.model.integer == 'bigint' else 'native_float_integer'
        value = Expression(emitter.at(f'{operation}({emitter.scalar(value).code})', node), 'int')
    if kind in REAL and tag != 'float':
        # PyNumber_Float on an int operand (formatfloat): huge values raise float()'s OverflowError.
        number = emitter.number(value)
        if emitter.model.integer == 'bigint':
            converted = emitter.at('(' + number + ').ratio(&Int::exact_small(1)).map_err(|_|"OverflowError: int too large to convert to float".to_owned())', node)
        else:
            converted = '((' + number + ') as f64)'
        value = Expression(converted, 'float')
    if dimensions is not None:
        return _integer_precision(emitter,node,directive,value,dimensions)
    return format_value(emitter, node, value, literal)


def _integer_precision(emitter, node, directive, value, dimensions):
    """Integer precision is a minimum digit count after sign and prefix; width pads the result."""
    from .native_classes import Expression
    from .native_formatting import format_value
    from .native import _string
    flags, kind = directive['flags'], directive['type']
    prefixed = '#' in flags and kind in {'x', 'X', 'o'}
    inner = ('+' if '+' in flags else ' ' if ' ' in flags else '') + ('#' if prefixed else '') + {'i': 'd', 'u': 'd'}.get(kind, kind)
    before, text = emitter.capture(format_value(emitter, node, value, Expression('NativeText::from(' + _string(inner) + ')', 'str', inner)))
    emitter.model.native_percent_precision_used = True
    width, precision, left = dimensions
    arguments = ','.join((precision,width,left,str('0' in flags).lower(),str(prefixed).lower()))
    padded = emitter.at(f'native_percent_precision(({text.code}).as_str(),{arguments})',node)
    return Expression('{' + before + 'NativeText::from(' + padded + ')}', 'str')


RUNTIME = r'''
fn native_percent_precision(text:&str,precision:usize,width:usize,left:bool,zero:bool,prefixed:bool)->Result<String,String>{
    let sign=usize::from(text.starts_with(['+','-',' ']));
    let head=sign+if prefixed{2}else{0};
    let digits=&text[head..];
    let digit_padding=precision.saturating_sub(digits.len());
    let length=text.len().checked_add(digit_padding).ok_or_else(||"MemoryError".to_owned())?;
    let width_padding=width.saturating_sub(length);
    let mut result=String::new();
    result.try_reserve_exact(length.max(width)).map_err(|_|"MemoryError".to_owned())?;
    if !left&&!zero{result.extend(std::iter::repeat(' ').take(width_padding));}
    result.push_str(&text[..head]);
    if !left&&zero{result.extend(std::iter::repeat('0').take(width_padding));}
    result.extend(std::iter::repeat('0').take(digit_padding));
    result.push_str(digits);
    if left{result.extend(std::iter::repeat(' ').take(width_padding));}
    Ok(result)
}
'''


def runtime(model):
    return RUNTIME if getattr(model, 'native_percent_precision_used', False) else ''


def _character(emitter, node, value, tag):
    """%c: an integer code point or a one-character string (formatchar in unicodeobject.c)."""
    from .native_classes import Expression
    from .native_class_builtins import _error, _type_name
    if tag == 'str':
        holder = emitter.fresh()
        failure = _error(emitter, node, 'str', 'format!("TypeError: %c requires an int or a unicode character, not a string of length {}",' + holder + '.chars().count())').code
        return Expression('{let ' + holder + '=' + value.code + '.clone();if ' + holder + '.chars().count()==1{' + holder + '}else{' + failure + '}}', 'str')
    if tag not in {'int', 'bool', 'int_bool'}:
        name = _type_name(emitter, value, node)
        return _error(emitter, node, 'str', 'format!("TypeError: %c requires an int or a unicode character, not {}",' + name + ')')
    before, number = emitter.capture(Expression(emitter.number(value), 'int'))
    wide = f'{number.code}.to_i128()' if emitter.model.integer == 'bigint' else f'Some({number.code} as i128)'
    point, character = emitter.fresh(), emitter.fresh()
    outside = _error(emitter, node, 'str', '"OverflowError: %c arg not in range(0x110000)".to_owned()').code
    surrogate = _error(emitter, node, 'str', '"NotImplementedError: native text cannot hold a lone surrogate code point from %c".to_owned()').code
    return Expression('{' + before + f'match {wide}.filter(|{point}|(0..=0x10FFFF).contains({point})){{None=>{outside},Some({point})=>'
                      + f'match char::from_u32({point} as u32){{Some({character})=>NativeText::from({character}.to_string()),None=>{surrogate}}}}}}}', 'str')


def _subscriptable(emitter, kind):
    from .native_classes import domain
    tag = domain(kind)
    if tag in {'dict', 'list', 'bytes', 'bytearray', 'array', 'range', 'globals_dict'}:
        return True
    if tag == 'object':
        owner = emitter.model.classes.get(kind.name)
        return owner is not None and '__getitem__' in owner.methods
    return False


def emit(emitter, operator, left, right, node, wanted):
    from .native_classes import Expression
    if _format_bytes(node):
        # The numeric directives produce ASCII text; bytes_format reports its own leftover message.
        text = _emit(emitter, operator, left, right, node, 'str', node.left.value.decode('ascii'), 'bytes')
        held = emitter.fresh()
        code = '{let ' + held + '=' + text.code + ';' + held + '.as_str().as_bytes().to_vec()}'
        return Expression(emitter.coerce(Expression(code, 'bytes'), wanted, node), wanted)
    if not _format_string(node):
        return None
    return _emit(emitter, operator, left, right, node, wanted, node.left.value, 'string')


def _missing_operand(emitter, node):
    from .native_classes import Expression
    failed = emitter.at('Err::<NativeText,String>("TypeError: not enough arguments for format string".to_owned())', node)
    return Expression(failed, 'str')


def _named_values(emitter, node, holder, directives):
    from .native_classes import Expression, shape
    from .native_types import alternatives, union_type

    kind = union_type(*(shape(part.record.value) for part in alternatives(holder.kind)))
    values = []
    for index, directive in enumerate(directives):
        if 'key' in directive:
            key = emitter.literal_value(directive['key'], 'str', node)
            value = emitter.model.mappings.emit_get(emitter, node, holder, key, kind)
        elif index == 0:
            value = Expression(f'({holder.code}).clone()', holder.kind)
        else:
            value = _missing_operand(emitter, node)
        values.append(value)
        values.extend(_missing_operand(emitter,node) for _ in range(_arity(directive)-1))
    return values


def _star_integer(emitter,node,value,*,width):
    """The PyLong_Check gate does not call __index__ on other objects."""
    from .native_classes import Expression
    from .native_int_enum import as_int
    from .native_unions import project

    target = 'isize' if width else 'i32'
    c_name = 'ssize_t' if width else 'int'

    def check(kind, code):
        current = as_int(Expression(code,kind))
        if current.kind not in {'int','bool','int_bool','wide'}:
            failure = emitter.at(f'Err::<{target},String>("TypeError: * wants int".to_owned())',node)
            return '{let _=&(' + code + ');' + failure + '}'
        if current.kind=='wide':
            exact = f'({current.code}).to_i128()'
        else:
            integer = emitter.number(current)
            exact = (f'({integer}).to_i128()' if emitter.model.integer=='bigint'
                     else f'Some(({integer}) as i128)')
        checked = f'({exact}).and_then(|value|{target}::try_from(value).ok())'
        return emitter.at(checked+f'.ok_or_else(||"OverflowError: Python int too large to convert to C {c_name}".to_owned())',node)

    return project(value.kind,value.code,check)


def _literal_size(emitter,node,text,*,width,label):
    from .native import _string
    from sys import maxsize

    digits = (text or '').lstrip('0') or '0'
    maximum = str(maxsize if width else 2**31-1)
    if (len(digits),digits)<=(len(maximum),maximum):
        return '',digits
    detail = 'width' if width else 'prec' if label=='bytes' else 'precision'
    name = emitter.fresh()
    failure = emitter.at('Err::<usize,String>('+_string(f'ValueError: {detail} too big')+'.to_owned())',node)
    return f'let {name}={failure};',name


def _dimensions(emitter,node,piece,remaining,label):
    left = str('-' in piece['flags']).lower()
    if piece['width']=='*':
        setup, operand = emitter.capture(next(remaining))
        converted = emitter.fresh()
        setup += f'let {converted}=' + _star_integer(emitter,node,operand,width=True) + ';'
        width = f'{converted}.checked_abs().unwrap_or(0) as usize'
        if left!='true':
            left = f'{converted}<0'
    else:
        setup,width = _literal_size(emitter,node,piece['width'],width=True,label=label)
    if piece['precision']=='*':
        before, operand = emitter.capture(next(remaining))
        converted = emitter.fresh()
        setup += before + f'let {converted}=' + _star_integer(emitter,node,operand,width=False) + ';'
        precision = f'{converted}.max(0) as usize'
    else:
        before,precision = _literal_size(emitter,node,piece['precision'],width=False,label=label)
        setup += before
    return setup,(width,precision,left)


def _emit(emitter, operator, left, right, node, wanted, template, label):
    from .native_classes import Expression
    from .native_types import TupleType
    pieces, _ = parse(template)
    directives = [piece for piece in pieces if isinstance(piece, dict)]
    from .native import _string
    from .native_types import tuple_field
    setup, holder = emitter.capture(right)
    from .native_types import TupleSequenceType, alternatives
    from .native_unions import union_kind
    if union_kind(right.kind) and any(isinstance(kind, (TupleType, TupleSequenceType)) for kind in alternatives(right.kind)):
        from .native_classes import ClassUnsupported
        raise ClassUnsupported(node, '%-formatting with a value that may or may not be a tuple needs per-alternative argument unpacking; that dispatch is not implemented',
                               types=(('right', right.kind),), proof='percent-format argument tuple dispatch')
    named = any('key' in directive for directive in directives)
    count = sum(_arity(directive) for directive in directives)
    extra = ''
    if named:
        values = _named_values(emitter, node, holder, directives)
    elif isinstance(right.kind, TupleSequenceType) and not getattr(right.kind, '_native_named_tuple', False):
        # Check for missing values only when their directive is reached.
        missing = emitter.at('Err::<(),String>("TypeError: not enough arguments for format string".to_owned())', node)
        values = [Expression('{if ' + holder.code + '.len()<=' + str(index) + '{' + missing + ';}' + holder.code + '.as_slice()[' + str(index) + '].clone()}', right.kind.element)
                  for index in range(count)]
        extra = f'if {holder.code}.len()>{count}{{'
    elif isinstance(right.kind, TupleType):
        values = [Expression(tuple_field(holder.code, index) + '.clone()', field)
                  for index, field in enumerate(right.kind.fields[:count])]
        if len(right.kind.fields) > count:
            extra = '{'
    elif not directives and _subscriptable(emitter, right.kind):
        # PyUnicode_Format does not reject an unused mapping operand.
        values = []
    else:
        values = [holder] if directives else []
        if not directives:
            extra = '{'
    values += [_missing_operand(emitter, node) for _ in range(count - len(values))]
    if extra:
        extra += emitter.at('Err::<(),String>("TypeError: not all arguments converted during ' + label + ' formatting".to_owned())', node) + ';}'
    result = emitter.fresh()
    parts = [setup, f'let mut {result}=String::new();']
    remaining = iter(values)
    for piece in pieces:
        if isinstance(piece, dict):
            dimensions = None
            if _arity(piece)>1 or piece['type'] in INTEGER and piece['precision'] is not None:
                before, dimensions = _dimensions(emitter,node,piece,remaining,label)
                parts.append(before)
            # Consume the value only after both fields have been checked.
            before, value = emitter.capture(next(remaining))
            parts.append(before)
            before, text = emitter.capture(_directive(emitter,node,piece,value,dimensions))
            parts.append(before + f'{result}.push_str(&({text.code}));')
        elif piece:
            parts.append(f'{result}.push_str({_string(piece)});')
    parts.append(extra)
    return Expression(emitter.coerce(Expression('{' + ''.join(parts) + f'NativeText::from({result})' + '}', 'str'), wanted, node), wanted)
