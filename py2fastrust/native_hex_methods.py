"""Typed class-frame hexadecimal float and byte conversions.

float.hex() writes CPython's exact form: ``[-]0x1.<13 hex digits>p<exp>``
for normal values, ``[-]0x0.<13 hex digits>p-1022`` for subnormals,
``0x0.0p+0`` for zeros and ``inf``/``nan``. bytes.hex() and bytearray.hex()
write two lowercase digits per byte. Separator arguments keep the positioned
diagnostic. ``bytes.fromhex(text)`` follows CPython's _PyBytes_FromHex:
whitespace may separate byte pairs, the first non-hexadecimal (or non-ASCII)
character is reported by position, and a lone final digit is an odd-length
error. ``float.fromhex(text)`` rounds the exact hexadecimal coefficient to
binary64 following CPython 3.14.
"""
import ast


def _sites(model):
    if not hasattr(model, 'hex_method_sites'):model.hex_method_sites = {}
    return model.hex_method_sites


def _bytes_type(model, plan, node, environment):
    from .references import BuiltinIdentity
    return isinstance(node, ast.Name) and model.builtin_identity(plan, node, environment) == BuiltinIdentity('bytes')


def analyze_call(model, plan, node, environment):
    from .native_classes import shape, domain, ClassUnsupported
    function = node.func
    if isinstance(function, ast.Attribute) and function.attr == 'fromhex' and _bytes_type(model, plan, function.value, environment):
        if node.keywords or len(node.args) != 1 or isinstance(node.args[0], ast.Starred):
            raise ClassUnsupported(node, 'bytes.fromhex takes exactly one positional argument; this call needs the TypeError path', proof='bytes.fromhex signature')
        argument = model.expression(plan, node.args[0], environment)
        tag = domain(shape(argument))
        if tag is None and not model.final:return model.cell(plan, node)
        if tag != 'str':
            raise ClassUnsupported(node.args[0], 'bytes.fromhex is implemented for str arguments; bytes-like arguments and the TypeError path are not', types=(('argument', shape(argument)),), proof='bytes.fromhex argument type')
        _sites(model)[(plan.index, id(node))] = 'fromhex'
        model.hex_methods_required = True
        return model.cell(plan, node, 'bytes')
    float_owner = False
    if isinstance(function, ast.Attribute) and function.attr == 'fromhex':
        from .native_aot_callables import function_kind
        from .native_type_objects import BuiltinClass, legacy_class

        owner = shape(model.expression(plan, function.value, environment))
        float_class = BuiltinClass('float')
        float_owner = owner in ('float', float_class) or (
            function_kind(owner) and owner.targets and all(legacy_class(target) == float_class for target in owner.targets)
        )
    if float_owner:
        if any(isinstance(arg, ast.Starred) for arg in node.args) or any(kw.arg is None for kw in node.keywords):
            raise ClassUnsupported(node, 'float.fromhex() argument expansion requires the runtime callable signature binder',
                                   proof='float.fromhex argument expansion')
        arguments = [model.expression(plan, arg, environment) for arg in node.args]
        for keyword in node.keywords:
            model.expression(plan, keyword.value, environment)
        error = None
        if node.keywords:
            error = 'float.fromhex() takes no keyword arguments'
        elif len(arguments) != 1:
            error = f'float.fromhex() takes exactly one argument ({len(arguments)} given)'
        elif shape(arguments[0]) is None and not model.final:
            return model.cell(plan, node)
        _sites(model)[(plan.index, id(node))] = ('float_fromhex', error)
        if error is None:
            model.float_fromhex_required = True
        return model.cell(plan, node, 'float')
    if not (isinstance(function, ast.Attribute) and function.attr == 'hex' and not node.args and not node.keywords):return None
    receiver = model.expression(plan, function.value, environment)
    tag = domain(shape(receiver))
    if tag is None and not model.final:return model.cell(plan, node)
    if tag not in {'float', 'bytes', 'bytearray'}:return None
    _sites(model)[(plan.index, id(node))] = tag
    model.hex_methods_required = True
    return model.cell(plan, node, 'str')


def emit_call(emitter, node):
    from .native_classes import Expression
    tag = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if tag is None:return None
    if isinstance(tag, tuple) and tag[0] == 'float_fromhex':
        from .native_float_identity import wrap
        from .native_unions import project

        def type_error(detail):
            rust = emitter.rust_type('float')
            return emitter.at(f'Err::<{rust},String>("TypeError: {detail}".to_owned())', node)

        before = 'let _=' + emitter.expression(node.func.value).code + ';'
        if tag[1] is not None:
            arguments = [*node.args, *(kw.value for kw in node.keywords)]
            before += ''.join('let _=' + emitter.expression(arg).code + ';' for arg in arguments)
            result = type_error(tag[1])
        else:
            captured, value = emitter.capture(emitter.expression(node.args[0]))
            before += captured

            def parse(kind, code):
                if kind == 'str':
                    result = emitter.at(f'class_float_fromhex(({code}).as_str())', node)
                    return wrap(emitter, result, node)
                return '{let _=&(' + code + ');' + type_error('bad argument type for built-in operation') + '}'

            result = project(value.kind, value.code, parse)
        return Expression('{' + before + result + '}', 'float')
    if tag == 'fromhex':
        # Reading the builtin bytes type name has no effect.
        before, value = emitter.capture(emitter.expression(node.args[0]))
        return Expression('{' + before + emitter.at('class_bytes_fromhex((' + value.code + ').as_str())', node) + '}', 'bytes')
    before, value = emitter.capture(emitter.expression(node.func.value))
    if tag == 'float':code = 'class_float_hex(' + emitter.scalar(value).code + ')'
    elif tag == 'bytes':code = 'class_bytes_hex(&(' + value.code + '))'
    else:code = 'class_bytes_hex(&(' + value.code + ').0.borrow())'
    text = emitter.fresh()
    return Expression('{' + before + 'let ' + text + '=' + code + ';NativeText::from(' + text + ')}', 'str')


RUNTIME = r'''
fn class_float_hex(value:f64)->String{
 if value.is_nan(){return "nan".to_owned();}
 if value.is_infinite(){return if value>0.0{"inf".to_owned()}else{"-inf".to_owned()};}
 let sign=if value.is_sign_negative(){"-"}else{""};
 let bits=value.to_bits();let exponent=((bits>>52)&0x7ff) as i64;let mantissa=bits&((1u64<<52)-1);
 if exponent==0&&mantissa==0{return format!("{}0x0.0p+0",sign);}
 if exponent==0{format!("{}0x0.{:013x}p-1022",sign,mantissa)}else{format!("{}0x1.{:013x}p{:+}",sign,mantissa,exponent-1023)}
}
fn class_bytes_fromhex(text:&str)->Result<Vec<u8>,String>{
 let position=|index:usize|format!("ValueError: non-hexadecimal number found in fromhex() arg at position {}",index);
 if let Some(index)=text.chars().position(|c|(c as u32)>=128){return Err(position(index));}
 let data=text.as_bytes();let count=data.len();let mut out=Vec::with_capacity(count/2);let mut index=0;
 let space=|c:u8|matches!(c,b' '|b'\t'|b'\n'|b'\r'|0x0b|0x0c);
 while index<count{
  if space(data[index]){while index<count&&space(data[index]){index+=1;}if index>=count{break;}}
  let Some(top)=(data[index] as char).to_digit(16)else{return Err(position(index));};index+=1;
  if index>=count{return Err("ValueError: fromhex() arg must contain an even number of hexadecimal digits".to_owned());}
  let Some(bottom)=(data[index] as char).to_digit(16)else{return Err(position(index));};index+=1;
  out.push((top*16+bottom) as u8);
 }
 Ok(out)
}
fn class_bytes_hex(data:&[u8])->String{
 let mut text=String::with_capacity(data.len()*2);
 for byte in data{use std::fmt::Write as _;write!(text,"{:02x}",byte).expect("String formatting failed");}
 text
}
'''


def runtime(model):
    pieces = []
    if getattr(model, 'hex_methods_required', False):
        pieces.append(RUNTIME)
    if getattr(model, 'float_fromhex_required', False):
        pieces.append(FLOAT_FROMHEX_RUNTIME)
    return '\n'.join(pieces)


# The coefficient scan and nibble rounding follow CPython 3.14 float_fromhex:
# https://github.com/python/cpython/blob/v3.14.4/Objects/floatobject.c#L1163-L1387
FLOAT_FROMHEX_RUNTIME = r'''
fn class_float_fromhex(text: &str) -> Result<f64, String> {
    let invalid = || "ValueError: invalid hexadecimal floating-point string".to_owned();
    let overflow = || "OverflowError: hexadecimal value too large to represent as a float".to_owned();
    let space = |byte| matches!(byte, b' ' | b'\t' | b'\n' | b'\r' | 0x0b | 0x0c);
    let hex = |byte: u8| (byte as char).to_digit(16).map(u64::from);
    let data = text.as_bytes();
    let mut index = 0;
    while data.get(index).is_some_and(|&byte| space(byte)) { index += 1; }
    let negative = data.get(index) == Some(&b'-');
    let sign = u64::from(negative) << 63;
    if matches!(data.get(index), Some(b'+' | b'-')) { index += 1; }
    let trimmed_end = data[index..].iter().rposition(|&byte| !space(byte)).map_or(index, |last| index + last + 1);
    let trimmed = &data[index..trimmed_end];
    if trimmed.eq_ignore_ascii_case(b"inf") || trimmed.eq_ignore_ascii_case(b"infinity") {
        return Ok(f64::from_bits(sign | f64::INFINITY.to_bits()));
    }
    if trimmed.eq_ignore_ascii_case(b"nan") {
        return Ok(f64::from_bits(sign | f64::NAN.to_bits()));
    }
    if data[index..].starts_with(b"0x") || data[index..].starts_with(b"0X") { index += 2; }
    let start = index;
    while data.get(index).and_then(|&byte| hex(byte)).is_some() { index += 1; }
    let integer_digits = index - start;
    let mut fraction_digits = 0;
    if data.get(index) == Some(&b'.') {
        index += 1;
        let fraction_start = index;
        while data.get(index).and_then(|&byte| hex(byte)).is_some() { index += 1; }
        fraction_digits = index - fraction_start;
    }
    let digits = integer_digits + fraction_digits;
    if digits == 0 { return Err(invalid()); }
    let min_exp = std::ffi::c_long::MIN as i128 / 2;
    let max_exp = std::ffi::c_long::MAX as i128 / 2;
    if digits as i128 > (-1074 - min_exp).min(max_exp + 1 - 1024) / 4 {
        return Err("ValueError: hexadecimal string too long to convert".to_owned());
    }

    let mut exponent = 0i128;
    if matches!(data.get(index), Some(b'p' | b'P')) {
        index += 1;
        let exponent_negative = data.get(index) == Some(&b'-');
        if matches!(data.get(index), Some(b'+' | b'-')) { index += 1; }
        let digits_start = index;
        while let Some(byte @ b'0'..=b'9') = data.get(index).copied() {
            exponent = exponent.saturating_mul(10).saturating_add(i128::from(byte - b'0'));
            index += 1;
        }
        if index == digits_start { return Err(invalid()); }
        if exponent_negative { exponent = -exponent; }
    }

    let digit = |position: usize| {
        hex(data[start + position + usize::from(position >= integer_digits)]).unwrap()
    };
    let mut bits = 0;
    if let Some(first) = (0..digits).find(|&position| digit(position) != 0) {
        if exponent > max_exp { return Err(overflow()); }
        if exponent >= min_exp {
            exponent -= 4 * fraction_digits as i128;
            let top = exponent + 4 * (digits - first - 1) as i128
                + i128::from(u64::BITS - digit(first).leading_zeros());
            if top > 1024 { return Err(overflow()); }
            if top >= -1074 {
                let low = top.max(-1021) - 53;
                let mut coefficient = 0u64;
                if exponent >= low {
                    for position in first..digits {
                        coefficient = (coefficient << 4) | digit(position);
                    }
                } else {
                    let discarded = low - exponent - 1;
                    let key = digits - (discarded / 4) as usize - 1;
                    let halfway = 1 << (discarded % 4);
                    for position in first..key {
                        coefficient = (coefficient << 4) | digit(position);
                    }
                    let rounded_digit = digit(key);
                    coefficient = (coefficient << 4) | (rounded_digit & (16 - 2 * halfway));
                    // A halfway bit rounds up when the retained value is odd or a lower bit is set.
                    if rounded_digit & halfway != 0 &&
                        (coefficient & (2 * halfway) != 0 || rounded_digit & (halfway - 1) != 0 ||
                        (key + 1..digits).any(|position| digit(position) != 0))
                    {
                        coefficient += 2 * halfway;
                    }
                    exponent += 4 * (digits - key - 1) as i128;
                }
                if coefficient != 0 {
                    let high = i128::from(u64::BITS - 1 - coefficient.leading_zeros());
                    let unbiased = exponent + high;
                    if unbiased >= 1024 { return Err(overflow()); }
                    if unbiased < -1022 {
                        let shift = exponent + 1074;
                        bits = if shift < 0 { coefficient >> -shift } else { coefficient << shift };
                    } else {
                        let mantissa = if high < 52 { coefficient << (52 - high) }
                                       else { coefficient >> (high - 52) };
                        bits = ((unbiased + 1023) as u64) << 52 | (mantissa & ((1u64 << 52) - 1));
                    }
                }
            }
        }
    }
    while data.get(index).is_some_and(|&byte| space(byte)) { index += 1; }
    if index != data.len() { return Err(invalid()); }
    Ok(f64::from_bits(sign | bits))
}
'''
