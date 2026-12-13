"""str padding, prefix and ASCII case transforms following Objects/unicodeobject.c (3.14).

ljust/rjust/center/zfill return the receiver unchanged when it is already at
least ``width`` long; otherwise they pad by code points (bytes in the ASCII
profile). center puts ``marg // 2 + (marg & width & 1)`` fill characters on
the left. zfill moves a leading sign in front of the zeros. removeprefix and
removesuffix drop one matching affix. swapcase, capitalize and title use the
ASCII case rules of the default profile; Unicode mode keeps them positioned
diagnostics, as for upper() and lower().
"""
import ast

PADDING = {'ljust': 0, 'rjust': 1, 'center': 2, 'zfill': 3}
CASES = {'swapcase': 0, 'capitalize': 1, 'title': 2, 'casefold': 3}
AFFIXES = {'removeprefix': True, 'removesuffix': False}
NAMES = frozenset(PADDING) | frozenset(CASES) | frozenset(AFFIXES)
# bytes padding and affixes (Objects/bytes_methods.c, Objects/bytesobject.c); bytes case methods live elsewhere.
BYTES_NAMES = frozenset(PADDING) | frozenset(AFFIXES)
ARITY = {'ljust': (1, 2), 'rjust': (1, 2), 'center': (1, 2), 'zfill': (1, 1),
         'swapcase': (0, 0), 'capitalize': (0, 0), 'title': (0, 0), 'casefold': (0, 0), 'removeprefix': (1, 1), 'removesuffix': (1, 1)}
INTEGRAL = frozenset({'int', 'bool', 'int_bool'})


def requires_frames(unit, analysis):
    from .native_constraints import MethodValue
    from .native_text_receiver_facts import builtin_text_receiver_kinds
    nodes = {unit.ordinal(node): node for node in ast.walk(unit.tree)}
    for scope in analysis.scopes.values():
        for ordinal, fact in scope.calls.items():
            for identity in fact.identity.alternatives:
                if isinstance(identity, MethodValue) and identity.name in NAMES:
                    if builtin_text_receiver_kinds(unit, scope, nodes.get(ordinal), identity, allowed=frozenset({'str'})):
                        return True
                if isinstance(identity, MethodValue) and identity.name in BYTES_NAMES:
                    if builtin_text_receiver_kinds(unit, scope, nodes.get(ordinal), identity, allowed=frozenset({'bytes'})):
                        return True
    return False


def _arity_error(name, arguments, keywords, owner='str'):
    low, high = ARITY[name]
    if keywords:
        return f'TypeError: {owner}.{name}() takes no keyword arguments'
    count = len(arguments)
    if low <= count <= high:
        return None
    if low == high:
        return f'TypeError: {owner}.{name}() takes exactly one argument ({count} given)' if low == 1 else f'TypeError: {owner}.{name}() takes no arguments ({count} given)'
    if count < low:
        return f'TypeError: {name} expected at least {low} argument, got {count}'
    return f'TypeError: {name} expected at most {high} arguments, got {count}'


def analyze(model, plan, node, receiver, arguments, keywords):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives
    name = node.func.attr
    from .native_bytearray import BYTEARRAY
    if name in BYTES_NAMES and shape(receiver) in {'bytes', BYTEARRAY}:
        return _analyze_bytes(model, plan, node, name, arguments, keywords, shape(receiver))
    if name not in NAMES or shape(receiver) != 'str':
        return None
    if name in CASES and model.string_mode != 'ascii':
        from .native_unicode_case import supported
        if not supported():
            raise ClassUnsupported(node, f'str.{name}() in Unicode mode needs Unicode 16.0.0 case-mapping data from the converting CPython',
                                   proof='Python Unicode case mapping and conditional casing')
    if _arity_error(name, arguments, keywords) is None:
        for argument in arguments:
            kinds = alternatives(shape(argument))
            if any(kind is None for kind in kinds):
                return model.cell(plan, node) if not model.final else None
    sites = getattr(model, 'text_transform_sites', None)
    if sites is None:
        sites = model.text_transform_sites = {}
    sites[(plan.index, id(node))] = name
    return model.cell(plan, node, 'str')


def _analyze_bytes(model, plan, node, name, arguments, keywords, receiver='bytes'):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives
    from .native_bytearray import BYTEARRAY, retain
    owner = 'bytes' if receiver == 'bytes' else 'bytearray'
    if _arity_error(name, arguments, keywords, owner) is None:
        for index, argument in enumerate(arguments):
            kinds = alternatives(shape(argument))
            if kinds is None or any(kind is None for kind in kinds):
                return model.cell(plan, node) if not model.final else None
            expected = INTEGRAL if name in PADDING and index == 0 else frozenset({'bytes', BYTEARRAY})
            if not set(kinds) <= expected:
                raise ClassUnsupported(node, f'this bytes.{name}() argument needs its index or buffer conversion protocol; builtin integers and bytes values are implemented',
                                       types=(('argument', shape(argument)),), proof='bytes transform argument conversion')
    sites = getattr(model, 'text_transform_sites', None)
    if sites is None:
        sites = model.text_transform_sites = {}
    sites[(plan.index, id(node))] = name
    return model.cell(plan, node, 'bytes' if receiver == 'bytes' else retain(model))


def _buffer(value):
    """An owned byte vector of a bytes or bytearray value."""
    return '(' + value.code + ').clone()' if value.kind == 'bytes' else '(' + value.code + ').0.borrow().clone()'


def _emit_bytes(emitter, node, name, receiver, arguments, keywords, wanted):
    from .native_classes import Expression
    from .native_class_builtins import _error
    from .native import _string
    owner = 'bytes' if receiver.kind == 'bytes' else 'bytearray'
    failure = _arity_error(name, arguments, list(keywords), owner)
    if failure is not None:
        return _error(emitter, node, wanted, _string(failure) + '.to_owned()')
    held = emitter.fresh()
    setup = 'let ' + held + ':Vec<u8>=' + _buffer(receiver) + ';'
    converted = []
    for value in arguments:
        if getattr(value.kind, '_native_bytearray', False):
            copy = emitter.fresh()
            setup += 'let ' + copy + ':Vec<u8>=' + _buffer(value) + ';'
            value = Expression(copy, 'bytes')
        converted.append(value)
    arguments = converted
    data = '&' + held + '[..]'
    if name in PADDING:
        used = getattr(emitter.model, 'text_transforms_used', None)
        if used is None:
            used = emitter.model.text_transforms_used = set()
        used.add('bytes_pad')
        width = emitter.number(arguments[0])
        wide = '(' + width + ').to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + width + ') as i128)'
        fill = 'b"0"' if name == 'zfill' else 'b" "' if len(arguments) == 1 else '&(' + arguments[1].code + ')[..]'
        code = emitter.at(f'native_bytes_pad({data},{wide},{fill},{PADDING[name]},{_string(name)})', node)
    else:
        affix = '&(' + arguments[0].code + ')[..]'
        method = 'strip_prefix' if AFFIXES[name] else 'strip_suffix'
        code = f'{{let native_affix_data={data};native_affix_data.{method}({affix}).unwrap_or(native_affix_data).to_vec()}}'
    if owner == 'bytearray':
        return Expression(emitter.coerce(Expression('{' + setup + 'class_bytearray_new(' + code + ')}', receiver.kind), wanted, node), wanted)
    return Expression(emitter.coerce(Expression('{' + setup + code + '}', 'bytes'), wanted, node), wanted)


def emit(emitter, node, receiver, arguments, keywords, wanted):
    from .native_classes import Expression
    from .native_class_builtins import _error, _type_name
    from .native import _string
    from .native_unions import project
    name = getattr(emitter.model, 'text_transform_sites', {}).get((emitter.plan.index, id(node)))
    if name is not None and (receiver.kind == 'bytes' or getattr(receiver.kind, '_native_bytearray', False)):
        return _emit_bytes(emitter, node, name, receiver, arguments, keywords, wanted)
    if name is None or receiver.kind != 'str':
        return None
    failure = _arity_error(name, arguments, list(keywords))
    if failure is not None:
        return _error(emitter, node, wanted, _string(failure) + '.to_owned()')
    used = getattr(emitter.model, 'text_transforms_used', None)
    if used is None:
        used = emitter.model.text_transforms_used = set()
    unicode = str(emitter.model.string_mode != 'ascii').lower()
    text = '(' + receiver.code + ').as_str()'
    if name in PADDING:
        from .native_index_protocol import frame as integer_index
        number = integer_index(emitter, arguments[0], node)
        wide = '(' + number + ').to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
        # Argument Clinic checks the width, including overflow, before the fill.
        checked = emitter.at(wide + '.and_then(|width|isize::try_from(width).ok())'
                             '.ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())', node)
        width = emitter.fresh()

        def pad(fill):
            used.add('pad')
            call = f'native_text_pad({text},{width},{fill},{PADDING[name]},{unicode})'
            return 'NativeText::from(' + emitter.at(call, node) + ')'

        def fill(kind, value):
            if kind == 'str':
                return pad('(' + value + ').as_str()')
            typename = _type_name(emitter, Expression(value, kind), node)
            message = 'format!("TypeError: The fill character must be a unicode character, not {}",' + typename + ')'
            return _error(emitter, node, 'str', message).code

        if len(arguments) == 1:
            result = pad('"0"' if name == 'zfill' else '" "')
        else:
            result = project(arguments[1].kind, arguments[1].code, fill)
        code = f'{{let {width}={checked};{result}}}'
    elif name in CASES and emitter.model.string_mode != 'ascii':
        from .native_unicode_case import emit as unicode_case
        code = unicode_case(emitter, receiver.code, name)
    elif name in CASES:
        used.add('case')
        code = f'NativeText::from(native_text_ascii_case({text},{CASES[name]}))'
    else:
        method = 'strip_prefix' if AFFIXES[name] else 'strip_suffix'

        def affix(kind, value):
            if kind == 'str':
                return f'NativeText::from({text}.{method}(({value}).as_str()).unwrap_or({text}).to_owned())'
            typename = '"None"' if kind == 'none' else _type_name(emitter, Expression(value, kind), node)
            message = f'format!("TypeError: {name}() argument must be str, not {{}}",{typename})'
            return _error(emitter, node, 'str', message).code

        code = project(arguments[0].kind, arguments[0].code, affix)
    return Expression(emitter.coerce(Expression(code, 'str'), wanted, node), wanted)


PAD = r'''
fn native_text_pad(text:&str,width:isize,fill:&str,mode:u8,unicode:bool)->Result<String,String>{
    let mut fills=fill.chars();
    let fill=match(fills.next(),fills.next()){(Some(fill),None)=>fill,_=>return Err("TypeError: The fill character must be exactly one character long".to_owned())};
    let length=if unicode{text.chars().count()}else{text.len()};
    if width<=length as isize{return Ok(text.to_owned());}
    let width=width as usize;let marg=width-length;
    let left=match mode{0=>0,1|3=>marg,_=>marg/2+(marg&width&1)};
    let mut result=String::new();
    result.try_reserve(text.len()+marg*fill.len_utf8()).map_err(|_|"MemoryError".to_owned())?;
    if mode==3{
        let signed=text.starts_with(['+','-']);
        if signed{result.push_str(&text[..1]);}
        result.extend(std::iter::repeat('0').take(marg));
        result.push_str(if signed{&text[1..]}else{text});
        return Ok(result);
    }
    result.extend(std::iter::repeat(fill).take(left));result.push_str(text);result.extend(std::iter::repeat(fill).take(marg-left));
    Ok(result)
}
'''

BYTES_PAD = r'''
fn native_bytes_pad(data:&[u8],width:Option<i128>,fill:&[u8],mode:u8,name:&str)->Result<Vec<u8>,String>{
    let width=width.and_then(|width|isize::try_from(width).ok()).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())?;
    if fill.len()!=1{return Err(format!("TypeError: {name}(): argument 2 must be a byte string of length 1, not a bytes object of length {}",fill.len()));}
    let fill=fill[0];
    if width<=data.len() as isize{return Ok(data.to_vec());}
    let width=width as usize;let marg=width-data.len();
    let left=match mode{0=>0,1|3=>marg,_=>marg/2+(marg&width&1)};
    let mut result=Vec::new();
    result.try_reserve(width).map_err(|_|"MemoryError".to_owned())?;
    if mode==3{
        let signed=data.first().is_some_and(|byte|*byte==b'+'||*byte==b'-');
        if signed{result.push(data[0]);}
        result.extend(std::iter::repeat(b'0').take(marg));
        result.extend_from_slice(if signed{&data[1..]}else{data});
        return Ok(result);
    }
    result.extend(std::iter::repeat(fill).take(left));result.extend_from_slice(data);result.extend(std::iter::repeat(fill).take(marg-left));
    Ok(result)
}
'''

CASE = r'''
fn native_text_ascii_case(text:&str,mode:u8)->String{
    let mut result=String::with_capacity(text.len());let mut previous=false;
    for (index,c) in text.chars().enumerate(){
        let next=match mode{
            0=>if c.is_ascii_uppercase(){c.to_ascii_lowercase()}else{c.to_ascii_uppercase()},
            1=>if index==0{c.to_ascii_uppercase()}else{c.to_ascii_lowercase()},
            3=>c.to_ascii_lowercase(),
            _=>{let next=if previous{c.to_ascii_lowercase()}else{c.to_ascii_uppercase()};previous=c.is_ascii_alphabetic();next}
        };
        result.push(next);
    }
    result
}
'''


def runtime(model):
    used = getattr(model, 'text_transforms_used', ())
    return ('' if 'pad' not in used else PAD) + ('' if 'case' not in used else CASE) + ('' if 'bytes_pad' not in used else BYTES_PAD)
