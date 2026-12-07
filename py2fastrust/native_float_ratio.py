"""float.is_integer(), float.as_integer_ratio() and their int counterparts.

``x.is_integer()`` is False for infinities and NaN and otherwise compares
floor(x) with x. ``x.as_integer_ratio()`` returns the exact reduced ratio of
the binary64 value with a positive denominator, raising CPython's errors for
infinities and NaN. Fixed-width integer modes keep the modular integer
representation used by int(float); bigint mode is exact. On int receivers
``is_integer()`` is True and ``as_integer_ratio()`` is ``(x, 1)``.
"""
import ast

INTEGERS = frozenset({'int', 'bool', 'int_bool'})
METHODS = frozenset({'is_integer', 'as_integer_ratio'})


def _sites(model):
    if not hasattr(model, 'float_ratio_sites'):model.float_ratio_sites = {}
    return model.float_ratio_sites


def analyze_call(model, plan, node, environment):
    from .native_classes import ClassUnsupported, shape, domain
    from .native_types import TupleType
    function = node.func
    if not (isinstance(function, ast.Attribute) and function.attr in METHODS):return None
    receiver = model.expression(plan, function.value, environment)
    tag = domain(shape(receiver))
    if tag is None and not model.final:return model.cell(plan, node)
    if tag != 'float' and tag not in INTEGERS:return None
    if node.args or node.keywords:
        raise ClassUnsupported(node, function.attr + '() takes no arguments; the TypeError path for extra arguments is not implemented', proof='numeric method signature')
    _sites(model)[(plan.index, id(node))] = (function.attr, 'float' if tag == 'float' else 'int')
    if function.attr == 'is_integer':return model.cell(plan, node, 'bool')
    if tag == 'float':model.float_ratio_required = True
    result = model.cell(plan, node)
    model.contribute(result, model.cell_for_kind(TupleType(('int', 'int'))), node)
    return result


def emit_call(emitter, node):
    from .native_classes import Expression
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site is None:return None
    method, kind = site
    before, value = emitter.capture(emitter.expression(node.func.value))
    temp = emitter.fresh()
    if kind == 'int':
        number = emitter.number(value)
        if method == 'is_integer':return Expression('{' + before + 'let _=' + number + ';true}', 'bool')
        return Expression('{' + before + 'let ' + temp + '=' + number + ';(' + temp + ',' + emitter.literal(1) + ')}', emitter.kind(node))
    scalar = emitter.scalar(value).code
    if method == 'is_integer':
        return Expression('{' + before + 'let ' + temp + ':f64=' + scalar + ';' + temp + '.is_finite()&&' + temp + '.floor()==' + temp + '}', 'bool')
    return Expression('{' + before + emitter.at('class_float_ratio(' + scalar + ')', node) + '}', emitter.kind(node))


FIXED = r'''
fn class_float_ratio(value:f64)->Result<(NativeInt,NativeInt),String>{
 if value.is_nan(){return Err("ValueError: cannot convert NaN to integer ratio".to_owned());}
 if value.is_infinite(){return Err("OverflowError: cannot convert Infinity to integer ratio".to_owned());}
 if value==0.0{return Ok((0,1));}
 let bits=value.to_bits();let exponent=((bits>>52)&2047)as i32;
 let mut mantissa=(bits&((1u64<<52)-1))|if exponent==0{0}else{1u64<<52};
 let mut power=if exponent==0{-1074}else{exponent-1075};
 if power<0{let shift=(mantissa.trailing_zeros()as i32).min(-power);mantissa>>=shift;power+=shift;}
 let shl=|value:NativeInt,shift:i32|->NativeInt{if shift>=INT_BITS as i32{0}else{value.wrapping_shl(shift as u32)}};
 let (numerator,denominator)=if power>=0{(shl(mantissa as NativeInt,power),1)}else{(mantissa as NativeInt,shl(1,-power))};
 Ok((if bits>>63!=0{numerator.wrapping_neg()}else{numerator},denominator))
}
'''

BIG = r'''
fn class_float_ratio(value:f64)->Result<(Int,Int),String>{
 if value.is_nan(){return Err("ValueError: cannot convert NaN to integer ratio".to_owned());}
 if value.is_infinite(){return Err("OverflowError: cannot convert Infinity to integer ratio".to_owned());}
 if value==0.0{return Ok((Int::from_i128(0),Int::from_i128(1)));}
 let bits=value.to_bits();let exponent=((bits>>52)&2047)as i32;
 let mut mantissa=(bits&((1u64<<52)-1))|if exponent==0{0}else{1u64<<52};
 let mut power=if exponent==0{-1074}else{exponent-1075};
 if power<0{let shift=(mantissa.trailing_zeros()as i32).min(-power);mantissa>>=shift;power+=shift;}
 let mantissa=Int::from_i128(if bits>>63!=0{-(mantissa as i128)}else{mantissa as i128});
 if power>=0{Ok((mantissa.shl(&Int::from_i128(power as i128))?,Int::from_i128(1)))}
 else{Ok((mantissa,Int::from_i128(1).shl(&Int::from_i128(-power as i128))?))}
}
'''


def runtime(model):
    if not getattr(model, 'float_ratio_required', False):return ''
    return BIG if model.integer == 'bigint' else FIXED
