"""Shared mathematical operations over already captured native arguments."""
from .native import _Expression, _Unsupported, _string
from .native_types import TupleType, TupleSequenceType, ListType, list_type, alternatives
from .native_unions import project, union_kind


INTEGER_NAMES=frozenset({'gcd','lcm','isqrt','factorial','comb','perm'})
LOG_NAMES=frozenset({'log','log2','log10'})
# One-argument libm functions with CPython's math_1 error checks, in the
# operation order of native_math_unary.
UNARY_NAMES=('exp','exp2','expm1','sin','cos','tan','asin','acos','atan','sinh','cosh','tanh',
             'asinh','acosh','atanh','log1p','fabs','erf','erfc','cbrt')
BINARY_NAMES=('atan2','copysign','fmod','pow','remainder')
ANGLE_SCALES = {'degrees': '180.0/std::f64::consts::PI', 'radians': 'std::f64::consts::PI/180.0'}
FLOAT_NAMES=frozenset({'sqrt'})|LOG_NAMES|frozenset(UNARY_NAMES)|frozenset(BINARY_NAMES)|frozenset(ANGLE_SCALES)
REAL_NAMES=frozenset({'sqrt','floor','ceil','trunc'})|LOG_NAMES|frozenset(UNARY_NAMES)|frozenset(BINARY_NAMES)|frozenset(ANGLE_SCALES)
PREDICATE_NAMES=frozenset({'isnan','isinf','isfinite'})
# Euclidean norms with CPython's vector_norm (scaled, compensated, corrected).
NORM_NAMES=frozenset({'hypot','dist'})
# One-argument float functions computed exactly from the bits (math.ulp).
BITS_NAMES=frozenset({'ulp'})
FLOAT_NAMES=FLOAT_NAMES|NORM_NAMES|BITS_NAMES
NAMES=INTEGER_NAMES|REAL_NAMES|PREDICATE_NAMES|NORM_NAMES|BITS_NAMES

def result_kind(identity):return 'bool'if identity.name in PREDICATE_NAMES else'float'if identity.name in FLOAT_NAMES else'int'

def requires_frames(analysis,integer):
    if integer!='bigint':return False
    for scope in analysis.scopes.values():
        for fact in scope.calls.values():
            if any(accepts(identity)and identity.name in PREDICATE_NAMES for identity in fact.identity.alternatives):return True
            if not any(accepts(identity)and identity.name in REAL_NAMES for identity in fact.identity.alternatives):continue
            if any(accepts(identity)and identity.name in FLOAT_NAMES for identity in fact.identity.alternatives):return True
            if any(value.unknown or value.unbound or 'float'in value.alternatives for value in fact.positional):return True
    return False


def accepts(identity):
    from .native_module_calls import BuiltinRef
    return isinstance(identity, BuiltinRef) and identity.module == 'math' and identity.name in NAMES


def binding_error(name, arguments, keywords):
    if keywords:
        return f'TypeError: math.{name}() takes no keyword arguments'
    count = len(arguments)
    if name == 'dist' and count != 2:
        return f'TypeError: dist expected 2 arguments, got {count}'
    if name in BITS_NAMES and count != 1:
        return f'TypeError: math.{name}() takes exactly one argument ({count} given)'
    if name in BINARY_NAMES:
        return None if count == 2 else f'TypeError: {name} expected 2 arguments, got {count}'
    if name in ({'isqrt','factorial'}|REAL_NAMES|PREDICATE_NAMES)-{'log'} and count != 1:
        return f'TypeError: math.{name}() takes exactly one argument ({count} given)'
    if name=='log':
        if count<1:return f'TypeError: log expected at least 1 argument, got {count}'
        if count>2:return f'TypeError: log expected at most 2 arguments, got {count}'
    if name == 'comb' and count != 2:
        return f'TypeError: comb expected 2 arguments, got {count}'
    if name == 'perm':
        if count < 1:
            return f'TypeError: perm expected at least 1 argument, got {count}'
        if count > 2:
            return f'TypeError: perm expected at most 2 arguments, got {count}'
    return None


def _index_kind(kind):
    return (kind in {'int', 'bool', 'int_bool', 'none', 'float', 'str', 'bytes'}
            or list_type(kind) or isinstance(kind, (TupleType, TupleSequenceType)))


def analyze(model, plan, node, identity, captured_arg_cells, kw_pairs, environment, *, factory=None):
    if not accepts(identity):
        return None
    from .native_classes import shape, ClassUnsupported
    if binding_error(identity.name, captured_arg_cells, kw_pairs) is None:
        for index, value in enumerate(captured_arg_cells):
            kind = shape(value)
            from .native_types import EmptyType
            # An element with no producer yet (EmptyType) is provisional until the final pass.
            if (kind is None or isinstance(kind, EmptyType)) and not model.final:
                continue
            if identity.name == 'dist':
                if not all(isinstance(choice, TupleType) and all(_real_kind(field) for field in choice.fields)
                           or isinstance(choice, (TupleSequenceType, ListType)) and all(_real_kind(part) for part in alternatives(choice.element)) for choice in alternatives(kind)):
                    raise ClassUnsupported(node,'math.dist needs each point converted to a sequence of floats; fixed tuples of builtin numbers are implemented',types=((f'argument {index+1}',kind),),proof='math.dist point sequence protocol')
            elif identity.name in REAL_NAMES|PREDICATE_NAMES|NORM_NAMES|BITS_NAMES:
                if not all(_real_kind(choice)for choice in alternatives(kind)):
                    protocols={'sqrt':'__float__/__index__','floor':'__floor__/__float__/__index__','ceil':'__ceil__/__float__/__index__','trunc':'__trunc__'}.get(identity.name,'__float__/__index__')
                    raise ClassUnsupported(node,'math.'+identity.name+' needs its user '+protocols+' conversion protocol; the native adapter accepts captured builtin numbers and reports errors for closed builtin nonnumbers',types=((f'argument {index+1}',kind),),proof='canonical math real-number protocol')
            elif not all(_index_kind(choice) for choice in alternatives(kind)):
                raise ClassUnsupported(node, 'this math argument needs the Python __index__ protocol; '
                                       'its native protocol adapter is not implemented',
                                       types=((f'argument {index + 1}', kind),),
                                       proof='canonical integer-index protocol')
    model.native_math_functions = getattr(model, 'native_math_functions', set()) | {identity.name}
    return factory(result_kind(identity)) if factory is not None else model.cell(plan,node,result_kind(identity))


def _bits(generator):
    if hasattr(generator, 'bits'):
        return generator.bits
    return {'i64': 64, 'i128': 128, 'bigint': 0}[generator.model.integer]


def _temporary(generator):
    return generator.temporary() if hasattr(generator, 'temporary') else generator.fresh()


def _index(generator, value, node):
    if union_kind(value.kind):
        return project(value.kind, value.code,
                       lambda kind, code: _index(generator, _Expression('('+code+').clone()', kind), node))
    if value.kind in {'int', 'bool', 'int_bool'}:
        return generator.number(value)
    if not _index_kind(value.kind):
        raise _Unsupported('this math argument needs an unimplemented __index__ protocol adapter',
                           node=node, types=(('argument', value.kind),),
                           proof='canonical integer-index protocol')
    from .native_comparisons import _type_name
    message = _string("TypeError: '{}' object cannot be interpreted as an integer")
    error = f'Err::<NativeInt,String>(format!({message},{_type_name(value)}))'
    return generator.at(error, node)


def _real_kind(kind):
    from .native_classes import domain
    if getattr(kind,'_native_fraction',False):return True
    return domain(kind)in {'int','bool','int_bool','float','none','str','bytes','list','tuple','tuple_sequence','range','dict','set','dict_view','function','deque','globals_dict'}


def _real(generator,value,node,name):
    if union_kind(value.kind):
        return project(value.kind,value.code,lambda kind,code:_real(generator,_Expression('('+code+').clone()',kind),node,name))
    if value.kind in {'int','bool','int_bool'}:
        integer=generator.number(value)
        if name!='sqrt':return integer
        if _bits(generator):return '('+integer+') as f64'
        return generator.at('('+integer+').ratio(&Int::exact_small(1)).map_err(|_|"OverflowError: int too large to convert to float".to_owned())',node)
    if value.kind=='float':
        if hasattr(generator, 'model'):
            from .native_float_identity import raw
            value = raw(generator, value)
        if name=='sqrt':return value.code
        conversion='native_float_integer'if _bits(generator)else'Int::from_f64'
        return generator.at(conversion+'(('+value.code+').'+name+'())',node)
    if getattr(value.kind,'_native_fraction',False):
        # Fraction.__float__ divides the exact components; __floor__/__ceil__/__trunc__ stay exact.
        if name=='sqrt':return generator.at('('+value.code+').to_float()',node)
        from .native_fractions import _ordinary_integer
        held=_temporary(generator)
        if name=='trunc':exact='('+held+').trunc()'
        elif name=='floor':exact='('+held+').numerator.exact_divmod(&('+held+').denominator).expect("nonzero fraction denominator").0'
        else:exact='('+held+').numerator.exact_neg().exact_divmod(&('+held+').denominator).expect("nonzero fraction denominator").0.exact_neg()'
        return '{let '+held+'=('+value.code+').clone();'+_ordinary_integer(generator,exact)+'}'
    if not _real_kind(value.kind):
        raise _Unsupported('math.'+name+' needs its user conversion protocol; only builtin numeric values have a proved direct representation',node=node,types=(('argument',value.kind),),proof='canonical math real-number protocol')
    if hasattr(generator,'model'):
        from .native_class_builtins import _type_name
        typename=_type_name(generator,value,node)
    else:
        from .native_comparisons import _type_name
        typename=_type_name(value)
    message=("TypeError: type {} doesn't define __trunc__ method"if name=='trunc'else'TypeError: must be real number, not {}')
    result='f64'if name=='sqrt'else'NativeInt'
    return generator.at('Err::<'+result+',String>(format!('+_string(message)+','+typename+'))',node)


def _log_argument(generator,value,node,operation):
    if union_kind(value.kind):
        return project(value.kind,value.code,lambda kind,code:_log_argument(generator,_Expression('('+code+').clone()',kind),node,operation))
    if value.kind in {'int','bool','int_bool'}:
        integer=generator.number(value)
        if not _bits(generator):return generator.at('native_math_log_integer(&('+integer+'),'+str(operation)+')',node)
        saved=_temporary(generator)
        failure=generator.at('Err::<f64,String>("ValueError: expected a positive input".to_owned())',node)
        result=generator.at('native_math_logarithm('+saved+' as f64,'+str(operation)+')',node)
        return '{let '+saved+'='+integer+';if '+saved+'<=0{'+failure+'}else{'+result+'}}'
    number=_real(generator,value,node,'sqrt')
    return generator.at('native_math_logarithm('+number+','+str(operation)+')',node)


def _predicate_argument(generator,value,node,name):
    if union_kind(value.kind):
        return project(value.kind,value.code,lambda kind,code:_predicate_argument(generator,_Expression('('+code+').clone()',kind),node,name))
    if not _real_kind(value.kind):
        raise _Unsupported('math.'+name+' needs a native real-number conversion adapter for this captured argument representation; that adapter is not implemented',node=node,types=(('argument',value.kind),),proof='canonical math real-number protocol')
    return _real(generator,value,node,'sqrt')


def emit(generator, node, identity, captured_arg_Expressions, kw_map, wanted=None):
    """Do not evaluate a callee or source argument: the caller captured them."""
    if not accepts(identity):
        return None
    owner = getattr(generator, 'model', generator)
    owner.native_math_functions = getattr(owner, 'native_math_functions', set()) | {identity.name}
    if owner is generator:
        generator.has_native_modules = True
    raw_kind=result_kind(identity)
    if wanted is None:wanted=raw_kind
    if identity.name in REAL_NAMES and not hasattr(generator,'model'):generator.has_extended_scalars=True
    error = binding_error(identity.name, captured_arg_Expressions, kw_map)
    if error is not None:
        result='bool'if raw_kind=='bool'else'f64'if raw_kind=='float'else'NativeInt'
        code=generator.at(f'Err::<{result},String>({_string(error)}.into())',node)
    elif identity.name == 'ulp':
        code='native_math_ulp('+_real(generator,captured_arg_Expressions[0],node,'sqrt')+')'
    elif identity.name == 'hypot':
        names=[_temporary(generator) for _ in captured_arg_Expressions]
        lines=''.join('let '+name+':f64='+_real(generator,value,node,'sqrt')+';' for name,value in zip(names,captured_arg_Expressions))
        code='{'+lines+'native_math_norm(&mut ['+','.join(names)+'])}'
    elif identity.name == 'dist':
        points=[]
        lines=''
        for value in captured_arg_Expressions:
            point=_temporary(generator)
            def coordinates(kind,text):
                if isinstance(kind,(TupleSequenceType,ListType)):
                    # math_dist_impl converts a non-tuple point with PySequence_Tuple first.
                    owner,item,values=_temporary(generator),_temporary(generator),_temporary(generator)
                    items=owner+'.borrow().iter()'if isinstance(kind,ListType)else owner+'.iter()'
                    number=_real(generator,_Expression(item+'.clone()',kind.element),node,'sqrt')
                    return ('{let '+owner+'=('+text+').clone();let mut '+values+':Vec<f64>=Vec::new();for '+item+' in '+items+'{'
                            +values+'.push('+number+');}Ok::<Vec<f64>,String>('+values+')}')
                if not isinstance(kind,TupleType):
                    raise _Unsupported('math.dist needs each point converted to a sequence of floats; fixed tuples of builtin numbers are implemented',node=node,types=(('point',kind),),proof='math.dist point sequence protocol')
                owner=_temporary(generator)
                items=','.join(_real(generator,_Expression(owner+'.'+str(index)+'.clone()',field),node,'sqrt') for index,field in enumerate(kind.fields))
                return '{let '+owner+'=&('+text+');Ok::<Vec<f64>,String>(vec!['+items+'])}'
            converted=project(value.kind,value.code,coordinates)if union_kind(value.kind)else coordinates(value.kind,value.code)
            lines+='let '+point+':Vec<f64>='+generator.at(converted,node)+';'
            points.append(point)
        code='{'+lines+generator.at('native_math_dist(&'+points[0]+',&'+points[1]+')',node)+'}'
    elif identity.name in PREDICATE_NAMES:
        value=_predicate_argument(generator,captured_arg_Expressions[0],node,identity.name)
        method={'isnan':'is_nan','isinf':'is_infinite','isfinite':'is_finite'}[identity.name]
        code='('+value+').'+method+'()'
    elif identity.name in LOG_NAMES:
        operation={'log':0,'log2':1,'log10':2}[identity.name]
        code=_log_argument(generator,captured_arg_Expressions[0],node,operation)
        if len(captured_arg_Expressions)==2:
            numerator,denominator=_temporary(generator),_temporary(generator)
            base=_log_argument(generator,captured_arg_Expressions[1],node,operation)
            divide=generator.at('native_float_div('+numerator+','+denominator+')',node)
            code='{let '+numerator+'='+code+';let '+denominator+'='+base+';'+divide+'}'
    elif identity.name in ANGLE_SCALES:
        value = _real(generator, captured_arg_Expressions[0], node, 'sqrt')
        code = f'({value})*({ANGLE_SCALES[identity.name]})'
    elif identity.name in UNARY_NAMES:
        value=_real(generator,captured_arg_Expressions[0],node,'sqrt')
        code=generator.at('native_math_unary('+value+','+str(UNARY_NAMES.index(identity.name))+')',node)
    elif identity.name in BINARY_NAMES:
        first,second=_temporary(generator),_temporary(generator)
        left=_real(generator,captured_arg_Expressions[0],node,'sqrt')
        right=_real(generator,captured_arg_Expressions[1],node,'sqrt')
        if identity.name=='remainder':
            operation='math_remainder('+first+','+second+').map_err(str::to_owned)'
        else:
            operation='native_math_binary('+first+','+second+','+str(BINARY_NAMES.index(identity.name))+')'
        call=generator.at(operation,node)
        code='{let '+first+':f64='+left+';let '+second+':f64='+right+';'+call+'}'
    elif identity.name in REAL_NAMES:
        value=_real(generator,captured_arg_Expressions[0],node,identity.name)
        code=generator.at('native_math_sqrt('+value+')',node)if identity.name=='sqrt'else value
    else:
        names, lines = [], []
        for index, value in enumerate(captured_arg_Expressions):
            if identity.name == 'perm' and index == 1 and value.kind == 'none':
                names.append(None)
                continue
            if identity.name == 'perm' and index == 1 and union_kind(value.kind) and 'none' in alternatives(value.kind):
                # perm(n, k) with k possibly None: None means k = n (math_perm_impl).
                name = _temporary(generator)
                carrier = 'NativeInt'
                optional = project(value.kind, value.code, lambda kind, code: 'None' if kind == 'none' else
                                   'Some(' + _index(generator, _Expression('(' + code + ').clone()', kind), node) + ')')
                lines.append(f'let {name}:Option<{carrier}>={optional};')
                names.append(('optional', name))
                continue
            name = _temporary(generator)
            lines.append(f'let {name}={_index(generator, value, node)};')
            names.append(name)
        name = identity.name
        if name in {'gcd', 'lcm'}:
            code = f'native_math_{name}(&[{",".join(names)}])'
        else:
            arguments = ['&' + names[0]] if not _bits(generator) else [names[0]]
            if name == 'comb':
                arguments.append('&' + names[1] if not _bits(generator) else names[1])
            elif name == 'perm':
                optional = names[1] if len(names) > 1 else None
                if isinstance(optional, tuple):
                    arguments.append(optional[1] + ('.as_ref()' if not _bits(generator) else ''))
                else:
                    arguments.append('None' if optional is None else
                                     'Some(' + ('&' if not _bits(generator) else '') + optional + ')')
            code = generator.at(f'native_math_{name}({",".join(arguments)})', node)
        code = '{' + ''.join(lines) + code + '}'
    if raw_kind == 'float' and hasattr(generator, 'model'):
        from .native_float_identity import wrap
        # A successful math result is a new float object, including NaNs.
        code = wrap(generator, code, node)
    result=_Expression(code,raw_kind)
    if wanted!=raw_kind:
        result = _Expression(generator.coerce(result, wanted, node), wanted)
    return result


_FIXED = r'''
fn native_math_unsigned_gcd(mut left:MathUnsigned,mut right:MathUnsigned)->MathUnsigned {
    while right!=0 {let remainder=left%right;left=right;right=remainder;}left
}
fn native_math_gcd(values:&[NativeInt])->NativeInt {
    let mut result:MathUnsigned=0;
    for value in values {result=native_math_unsigned_gcd(result,value.unsigned_abs());}
    result as NativeInt
}
fn native_math_lcm(values:&[NativeInt])->NativeInt {
    if values.len()<=2 {
        let mut result:MathUnsigned=1;
        for value in values {
            let value=value.unsigned_abs();
            if value==0{return 0;}
            result=(result/native_math_unsigned_gcd(result,value)).wrapping_mul(value);
        }
        return result as NativeInt;
    }
    let mut factors:Vec<MathUnsigned>=Vec::with_capacity(values.len());
    let mut result:MathUnsigned=1;
    for value in values {
        let mut remaining=value.unsigned_abs();
        if remaining==0{return 0;}
        for &factor in &factors {
            remaining/=native_math_unsigned_gcd(remaining,factor);
            if remaining==1{break;}
        }
        if remaining>1 {factors.push(remaining);result=result.wrapping_mul(remaining);}
    }
    result as NativeInt
}
fn native_math_isqrt(value:NativeInt)->Result<NativeInt,String> {
    if value<0{return Err("ValueError: isqrt() argument must be nonnegative".into());}
    let value=value as MathUnsigned;
    if value==0{return Ok(0);}
    let shift=(MathUnsigned::BITS-value.leading_zeros()+1)/2;
    let mut guess=(1 as MathUnsigned)<<shift;
    loop {
        let next=(guess+value/guess)/2;
        if next>=guess{return Ok(guess as NativeInt);}
        guess=next;
    }
}
fn native_math_factorial(value:NativeInt)->Result<NativeInt,String> {
    if value<0{return Err("ValueError: factorial() not defined for negative values".into());}
    if (value as MathUnsigned)>(isize::MAX as MathUnsigned) {
        return Err(format!("OverflowError: factorial() argument should not exceed {}",isize::MAX));
    }
    let count=value as MathUnsigned;
    if count-(count.count_ones()as MathUnsigned)>=NativeInt::BITS as MathUnsigned{return Ok(0);}
    let mut result:NativeInt=1;let mut factor:MathUnsigned=2;
    while factor<=count {result=result.wrapping_mul(factor as NativeInt);factor+=1;}
    Ok(result)
}
fn native_math_perm(n:NativeInt,k:Option<NativeInt>)->Result<NativeInt,String> {
    let k=match k{Some(value)=>value,None=>return native_math_factorial(n)};
    if n<0{return Err("ValueError: n must be a non-negative integer".into());}
    if k<0{return Err("ValueError: k must be a non-negative integer".into());}
    if k>n{return Ok(0);}
    if (k as MathUnsigned)>(isize::MAX as MathUnsigned){return Err(format!("OverflowError: k must not exceed {}",isize::MAX));}
    let n=n as MathUnsigned;let count=k as MathUnsigned;let mut index:MathUnsigned=0;
    let mut result:NativeInt=1;
    while index<count {
        result=result.wrapping_mul((n-index)as NativeInt);
        if result==0{return Ok(0);}
        index+=1;
    }
    Ok(result)
}
fn native_math_comb(n:NativeInt,k:NativeInt)->Result<NativeInt,String> {
    if n<0{return Err("ValueError: n must be a non-negative integer".into());}
    if k<0{return Err("ValueError: k must be a non-negative integer".into());}
    if k>n{return Ok(0);}
    let k=k.min(n-k)as MathUnsigned;
    if k>(isize::MAX as MathUnsigned){return Err(format!("OverflowError: min(n - k, k) must not exceed {}",isize::MAX));}
    let base=(n as MathUnsigned)-k;
    let mut numerator:MathUnsigned=1;let mut denominator:MathUnsigned=1;
    let mut twos:i32=0;let mut index:MathUnsigned=1;
    while index<=k {
        let top=base+index;let bottom=index;
        let top_twos=top.trailing_zeros();let bottom_twos=bottom.trailing_zeros();
        twos+=top_twos as i32-bottom_twos as i32;
        numerator=numerator.wrapping_mul(top>>top_twos);
        denominator=denominator.wrapping_mul(bottom>>bottom_twos);
        index+=1;
    }
    let mut inverse:MathUnsigned=1;let mut precision=1;
    while precision<MathUnsigned::BITS {
        inverse=inverse.wrapping_mul((2 as MathUnsigned).wrapping_sub(denominator.wrapping_mul(inverse)));
        precision*=2;
    }
    Ok(if twos as u32>=NativeInt::BITS{0}else{numerator.wrapping_mul(inverse).wrapping_shl(twos as u32)as NativeInt})
}
'''


def helpers(integer, names=NAMES):
    if not set(names)&NAMES:return ''
    pieces=[]
    if set(names)&INTEGER_NAMES:
        if integer=='bigint':
            from .native_module_calls import MATH_HELPERS
            pieces.append(MATH_HELPERS)
        else:
            bits={'i64':64,'i128':128}[integer]
            pieces.append(f'type MathUnsigned=u{bits};\n'+_FIXED)
    if 'sqrt'in names:
        pieces.append('fn native_math_sqrt(value:f64)->Result<f64,String>{if value<0.0{Err(format!("ValueError: expected a nonnegative input, got {}",native_float_text(value)))}else{Ok(value.sqrt())}}')
    if set(names)&NORM_NAMES:pieces.append(NORM_HELPERS)
    if 'ulp' in names:pieces.append(ULP_HELPER)
    if set(names)&set(UNARY_NAMES):pieces.append(UNARY_HELPERS)
    if set(names)&(set(BINARY_NAMES)-{'remainder'}):pieces.append(BINARY_HELPERS)
    if 'remainder' in names:
        from .native_math_accuracy import shared_runtime
        pieces.append(shared_runtime(('math_remainder',)))
    if set(names)&LOG_NAMES:
        pieces.append(LOG_HELPERS)
        if integer=='bigint':pieces.append(LOG_INTEGER_HELPERS)
    return '\n'.join(pieces)


# CPython math_ulp: the gap to the next float away from zero (or below at the largest).
ULP_HELPER=r'''
fn native_math_ulp(value:f64)->f64{
    let x=value.abs();
    if x.is_nan()||x.is_infinite(){return x;}
    let up=f64::from_bits(x.to_bits()+1);
    if up.is_infinite(){return x-f64::from_bits(x.to_bits()-1);}
    up-x
}
'''

# CPython Modules/mathmodule.c vector_norm, math_hypot and math_dist_impl.
NORM_HELPERS=r'''
fn native_math_frexp_exponent(value:f64)->i32{
    if value==0.0||!value.is_finite(){return 0;}
    let bits=value.to_bits();let exponent=((bits>>52)&0x7ff) as i32;
    if exponent==0{let scaled=value*f64::from_bits(0x4350000000000000);return native_math_frexp_exponent(scaled)-54;}
    exponent-1022
}
// ldexp(1.0, exponent) for the exponents vector_norm scales by (normal or subnormal).
fn native_math_power_of_two(exponent:i32)->f64{
    if exponent>=-1022{f64::from_bits(((1023+exponent) as u64)<<52)}else{f64::from_bits(1u64<<(52+1022+exponent))}
}
fn native_math_vector_norm(values:&mut [f64],max:f64,found_nan:bool)->f64{
    if max.is_infinite(){return max;}
    if found_nan{return f64::NAN;}
    if max==0.0||values.len()<=1{return max;}
    let max_e=native_math_frexp_exponent(max);
    if max_e< -1023{
        for value in values.iter_mut(){*value/=f64::MIN_POSITIVE;}
        return f64::MIN_POSITIVE*native_math_vector_norm(values,max/f64::MIN_POSITIVE,found_nan);
    }
    let scale=native_math_power_of_two(-max_e);
    let (mut csum,mut frac1,mut frac2)=(1.0f64,0.0f64,0.0f64);
    for value in values.iter(){
        let x=*value*scale;
        let hi=x*x;let lo=x.mul_add(x,-hi);
        let sum=csum+hi;let rest=(csum-sum)+hi;
        csum=sum;frac1+=lo;frac2+=rest;
    }
    let mut h=(csum-1.0+(frac1+frac2)).sqrt();
    let hi=-h*h;let lo=(-h).mul_add(h,-hi);
    let sum=csum+hi;let rest=(csum-sum)+hi;
    csum=sum;frac1+=lo;frac2+=rest;
    let x=csum-1.0+(frac1+frac2);
    h+=x/(2.0*h);
    h/scale
}
fn native_math_norm(values:&mut [f64])->f64{
    let mut max=0.0f64;let mut found_nan=false;
    for value in values.iter_mut(){*value=value.abs();found_nan|=value.is_nan();if *value>max{max=*value;}}
    native_math_vector_norm(values,max,found_nan)
}
fn native_math_dist(p:&[f64],q:&[f64])->Result<f64,String>{
    if p.len()!=q.len(){return Err("ValueError: both points must have the same number of dimensions".to_owned());}
    let mut diffs:Vec<f64>=p.iter().zip(q.iter()).map(|(a,b)|a-b).collect();
    Ok(native_math_norm(&mut diffs))
}
'''

LOG_HELPERS=r'''
fn native_math_logarithm(value:f64,operation:u8)->Result<f64,String>{
    if value<=0.0{return Err(format!("ValueError: expected a positive input, got {}",native_float_text(value)));}
    Ok(match operation{0=>value.ln(),1=>value.log2(),_=>value.log10()})
}
'''

LOG_INTEGER_HELPERS=r'''
fn native_math_log_integer(value:&Int,operation:u8)->Result<f64,String>{
    if value.is_negative()||value.is_zero(){return Err("ValueError: expected a positive input".to_owned());}
    let mut exponent=value.bit_length();
    if exponent<=1024{
        if let Ok(number)=value.ratio(&Int::exact_small(1)){return native_math_logarithm(number,operation);}
    }
    let scale=Int::exact_small(1).shl(&Int::from_i128(exponent as i128))?;
    let mut fraction=value.ratio(&scale)?;
    if fraction==1.0{
        fraction=0.5;
        exponent=exponent.checked_add(1).ok_or_else(||"OverflowError: integer logarithm exponent is too large".to_owned())?;
    }
    Ok(native_math_logarithm(fraction,operation)?+native_math_logarithm(2.0,operation)?*(exponent as f64))
}
'''


# CPython's math_1: a NaN result from a non-NaN input is a domain error, and
# an infinite result from a finite input is a range error for the functions
# that can overflow, otherwise a domain error. Functions Rust implements
# itself are called from the platform libm, as CPython does.
UNARY_HELPERS=r'''
unsafe extern "C" {
    fn asinh(value:f64)->f64;
    fn acosh(value:f64)->f64;
    fn atanh(value:f64)->f64;
    fn erf(value:f64)->f64;
    fn erfc(value:f64)->f64;
}
#[cfg_attr(unix, link(name="m"))]
unsafe extern "C" {
    fn cbrt(value:f64)->f64;
}
fn native_math_unary(value:f64,operation:u8)->Result<f64,String>{
    // Compile-time folding may round differently from the runtime libm.
    let value=std::hint::black_box(value);
    let result=match operation{
        0=>value.exp(),1=>value.exp2(),2=>value.exp_m1(),3=>value.sin(),4=>value.cos(),5=>value.tan(),
        6=>value.asin(),7=>value.acos(),8=>value.atan(),9=>value.sinh(),10=>value.cosh(),11=>value.tanh(),
        12=>unsafe{asinh(value)},13=>unsafe{acosh(value)},14=>unsafe{atanh(value)},15=>value.ln_1p(),
        16=>value.abs(),17=>unsafe{erf(value)},18=>unsafe{erfc(value)},_=>unsafe{cbrt(value)},
    };
    let overflow=matches!(operation,0|1|2|9|10);
    if result.is_nan()&&!value.is_nan()||result.is_infinite()&&value.is_finite()&&!overflow{
        let text=native_float_text(value);
        return Err(match operation{
            3|4|5=>format!("ValueError: expected a finite input, got {}",text),
            6|7=>format!("ValueError: expected a number in range from -1 up to 1, got {}",text),
            13=>format!("ValueError: expected argument value not less than 1, got {}",text),
            14=>format!("ValueError: expected a number between -1 and 1, got {}",text),
            15=>format!("ValueError: expected argument value > -1, got {}",text),
            _=>"ValueError: math domain error".to_owned(),
        });
    }
    if result.is_infinite()&&value.is_finite(){return Err("OverflowError: math range error".to_owned());}
    Ok(result)
}
'''

BINARY_HELPERS=r'''
fn native_math_binary(left:f64,right:f64,operation:u8)->Result<f64,String>{
    let(left,right)=std::hint::black_box((left,right));
    match operation{
        0=>Ok(left.atan2(right)),
        1=>Ok(left.copysign(right)),
        2=>{
            if right.is_infinite()&&left.is_finite(){return Ok(left);}
            let result=left%right;
            if result.is_nan()&&!left.is_nan()&&!right.is_nan(){return Err("ValueError: math domain error".to_owned());}
            Ok(result)
        }
        _=>{
            // math_pow_impl handles IEEE specials itself before calling pow().
            if !left.is_finite()||!right.is_finite(){
                return Ok(if left.is_nan(){if right==0.0{1.0}else{left}}
                    else if right.is_nan(){if left==1.0{1.0}else{right}}
                    else if left.is_infinite(){
                        let odd=right.is_finite()&&(right.abs()%2.0)==1.0;
                        if right>0.0{if odd{left}else{left.abs()}}else if right==0.0{1.0}else if odd{0.0f64.copysign(left)}else{0.0}
                    }else if left.abs()==1.0{1.0}
                    else if right>0.0&&left.abs()>1.0{right}
                    else if right<0.0&&left.abs()<1.0{-right}
                    else{0.0});
            }
            let result=left.powf(right);
            if left.is_finite()&&right.is_finite()&&!result.is_finite(){
                if result.is_nan()||left==0.0{return Err("ValueError: math domain error".to_owned());}
                return Err("OverflowError: math range error".to_owned());
            }
            Ok(result)
        }
    }
}
'''
