"""int.to_bytes and int.from_bytes on native integers and bytes.

``value.to_bytes(length=1, byteorder='big', *, signed=False)`` and
``int.from_bytes(bytes, byteorder='big', *, signed=False)`` bind their
arguments like CPython, evaluate the receiver and arguments in source order,
and check the byte order, the length and the value range with CPython's
messages. Fixed-width modes compute through i128; bigint mode uses the exact
integer arithmetic.
"""
import ast

from .call_semantics import CallBindingError, FunctionSignature, normalize_call

SIGNATURES = {
    'to_bytes': FunctionSignature.declaration(('length', 'byteorder'), keyword_only=('signed',),
                                              default_names=('length', 'byteorder', 'signed')),
    'from_bytes': FunctionSignature.declaration(('bytes', 'byteorder'), keyword_only=('signed',),
                                                default_names=('byteorder', 'signed')),
}


def _sites(model):
    if not hasattr(model, 'int_bytes_sites'):model.int_bytes_sites = {}
    return model.int_bytes_sites


def _builtin_int(model, plan, node, environment):
    from .native_classes import shape
    from .native_type_objects import BuiltinClass
    from .references import BuiltinIdentity
    if not isinstance(node, ast.Name):return False
    if model.builtin_identity(plan, node, environment) == BuiltinIdentity('int'):return True
    kind = shape(model.expression(plan, node, environment))
    return isinstance(kind, BuiltinClass) and kind.name == 'int'


def analyze(model, plan, node, environment):
    from .native_classes import ClassUnsupported, shape, domain
    function = node.func
    if not (isinstance(function, ast.Attribute) and function.attr in SIGNATURES):return None
    method = function.attr
    if method == 'to_bytes':
        receiver = model.expression(plan, function.value, environment)
        tag = domain(shape(receiver))
        if tag is None and not model.final:return model.cell(plan, node)
        if tag not in {'int', 'bool', 'int_bool'}:return None
    elif not _builtin_int(model, plan, function.value, environment):return None
    try:
        bound = SIGNATURES[method].plan(normalize_call(node))
    except CallBindingError:
        raise ClassUnsupported(node, 'this int.' + method + ' call needs the TypeError path for its argument binding; that error path is not implemented', proof='int byte conversion signature')
    values = {}
    for argument in list(node.args) + [keyword.value for keyword in node.keywords]:
        values[id(argument)] = model.expression(plan, argument, environment)
    expected = {'length': {'int', 'bool', 'int_bool'}, 'byteorder': {'str'}, 'bytes': {'bytes', 'bytearray'}}
    for argument, parameter in _parameters(node, method).items():
        if parameter == 'signed':continue
        tag = domain(shape(values[id(argument)]))
        if tag is None and not model.final:return model.cell(plan, node)
        if tag not in expected[parameter]:
            raise ClassUnsupported(argument, 'int.' + method + ' argument ' + repr(parameter) + ' of this type needs its conversion or TypeError path; that path is not implemented', types=((parameter, shape(values[id(argument)])),), proof='int byte conversion argument')
    _sites(model)[(plan.index, id(node))] = method
    model.int_bytes_required = True
    return model.cell(plan, node, 'bytes' if method == 'to_bytes' else 'int')


def _parameters(node, method):
    """{argument node: parameter name} for the explicit arguments of a bound call."""
    result = {}
    positional = [argument for argument in node.args]
    order = ('length', 'byteorder') if method == 'to_bytes' else ('bytes', 'byteorder')
    for argument, name in zip(positional, order):result[argument] = name
    for keyword in node.keywords:result[keyword.value] = keyword.arg
    return result


def emit(emitter, node):
    from .native_classes import Expression
    method = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if method is None:return None
    setup = ''
    receiver = None
    if method == 'to_bytes':
        before, receiver = emitter.capture(emitter.expression(node.func.value))
        setup += before
        receiver = emitter.number(receiver)
    # int.from_bytes: reading the builtin int name has no effect.
    captured = {}
    for argument, parameter in _parameters(node, method).items():
        before, value = emitter.capture(emitter.expression(argument))
        setup += before
        if parameter == 'signed':captured[parameter] = emitter.truth(value, argument)
        elif parameter in ('length',):captured[parameter] = emitter.number(value)
        elif parameter == 'bytes' and getattr(value.kind, '_native_bytearray', False):
            # The buffer protocol copies the bytearray's current contents.
            copy = emitter.fresh()
            setup += 'let ' + copy + ':Vec<u8>=(' + value.code + ').0.borrow().clone();'
            captured[parameter] = copy
        else:captured[parameter] = value.code
    order = captured.get('byteorder', 'NativeText::from("big")')
    signed = captured.get('signed', 'false')
    if method == 'to_bytes':
        length = captured.get('length', emitter.literal(1))
        call = f'class_int_to_bytes(&({receiver}),&({length}),({order}).as_str(),{signed})'
        return Expression('{' + setup + emitter.at(call, node) + '}', 'bytes')
    call = f'class_int_from_bytes(&({captured["bytes"]}),({order}).as_str(),{signed})'
    return Expression('{' + setup + emitter.at(call, node) + '}', 'int')


FIXED = r'''
fn class_int_byteorder(order:&str)->Result<bool,String>{
 match order{"little"=>Ok(true),"big"=>Ok(false),_=>Err("ValueError: byteorder must be either 'little' or 'big'".to_owned())}
}
fn class_int_to_bytes(value:&NativeInt,length:&NativeInt,order:&str,signed:bool)->Result<Vec<u8>,String>{
 let little=class_int_byteorder(order)?;
 let length=*length as i128;
 if length<0{return Err("ValueError: length argument must be non-negative".to_owned());}
 let value=*value as i128;
 if !signed&&value<0{return Err("OverflowError: can't convert negative int to unsigned".to_owned());}
 let fits=if length>=16{true}else{
  let bits=(length*8) as u32;
  if signed{if bits==0{value==0}else{let half=1i128<<(bits-1);value>=-half&&value<half}}else{value<(1i128<<bits)}
 };
 if !fits{return Err("OverflowError: int too big to convert".to_owned());}
 let mut out=Vec::with_capacity(length as usize);let mut rest=value;
 for _ in 0..length{out.push((rest&0xff) as u8);rest>>=8;}
 if !little{out.reverse();}
 Ok(out)
}
fn class_int_from_bytes(data:&[u8],order:&str,signed:bool)->Result<NativeInt,String>{
 let little=class_int_byteorder(order)?;
 let mut value:i128=0;let count=data.len();
 for index in 0..count{let byte=if little{data[count-1-index]}else{data[index]};value=value.wrapping_shl(8)|byte as i128;}
 if signed&&count>0&&count<16{let top=if little{data[count-1]}else{data[0]};if top&0x80!=0{value-=1i128<<(8*count);}}
 Ok(value as NativeInt)
}
'''

BIG = r'''
fn class_int_byteorder(order:&str)->Result<bool,String>{
 match order{"little"=>Ok(true),"big"=>Ok(false),_=>Err("ValueError: byteorder must be either 'little' or 'big'".to_owned())}
}
fn class_int_to_bytes(value:&Int,length:&Int,order:&str,signed:bool)->Result<Vec<u8>,String>{
 let little=class_int_byteorder(order)?;
 if length.is_negative(){return Err("ValueError: length argument must be non-negative".to_owned());}
 if !signed&&value.is_negative(){return Err("OverflowError: can't convert negative int to unsigned".to_owned());}
 let length=length.to_usize().ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())?;
 let base=Int::from_i128(256);let mut rest=value.clone();let mut out=Vec::new();
 for _ in 0..length{let (q,r)=rest.divmod(&base)?;out.push(r.to_i128().unwrap_or(0) as u8);rest=q;}
 let last_high=out.last().map_or(false,|byte|byte&0x80!=0);
 let fits=if value.is_negative(){rest==Int::from_i128(-1)&&(length>0&&last_high)}else{rest.is_zero()&&(!signed||!last_high)};
 if !fits&&!(length==0&&value.is_zero()){return Err("OverflowError: int too big to convert".to_owned());}
 if !little{out.reverse();}
 Ok(out)
}
fn class_int_from_bytes(data:&[u8],order:&str,signed:bool)->Result<Int,String>{
 let little=class_int_byteorder(order)?;
 let base=Int::from_i128(256);let mut value=Int::from_i128(0);let count=data.len();
 for index in 0..count{let byte=if little{data[count-1-index]}else{data[index]};value=value.exact_mul(&base).exact_add(&Int::from_i128(byte as i128));}
 if signed&&count>0{let top=if little{data[count-1]}else{data[0]};if top&0x80!=0{let mut span=Int::from_i128(1);for _ in 0..count{span=span.exact_mul(&base);}value=value.exact_add(&span.exact_neg());}}
 Ok(value)
}
'''


def runtime(model):
    if not getattr(model, 'int_bytes_required', False):return ''
    return BIG if model.integer == 'bigint' else FIXED
