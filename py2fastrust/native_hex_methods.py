"""float.hex(), bytes.hex() and bytearray.hex() without separators.

float.hex() writes CPython's exact form: ``[-]0x1.<13 hex digits>p<exp>``
for normal values, ``[-]0x0.<13 hex digits>p-1022`` for subnormals,
``0x0.0p+0`` for zeros and ``inf``/``nan``. bytes.hex() and bytearray.hex()
write two lowercase digits per byte. Separator arguments keep the positioned
diagnostic. ``bytes.fromhex(text)`` follows CPython's _PyBytes_FromHex:
whitespace may separate byte pairs, the first non-hexadecimal (or non-ASCII)
character is reported by position, and a lone final digit is an odd-length
error.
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
    return RUNTIME if getattr(model, 'hex_methods_required', False) else ''
