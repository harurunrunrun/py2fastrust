"""math.fma, frexp, ldexp and modf on int, bool and float values (Modules/mathmodule.c, 3.14).

Arguments convert to binary64 (huge bigint values raise float()'s
OverflowError). fma rounds once; a NaN from non-NaN inputs raises
"invalid operation in fma" and an infinity from finite inputs raises
"overflow in fma". frexp and modf return CPython's special-value pairs for
zeros, infinities and NaNs. ldexp takes an integer exponent, clamps it to the
C int range as math_ldexp_impl does, scales without double rounding and raises
"math range error" on overflow. gamma and lgamma port CPython's own Lanczos
m_tgamma/m_lgamma (not the platform libm) with math_1a's error mapping: EDOM
raises "expected a noninteger or positive integer, got <repr>" and ERANGE
raises "math range error" unless the result is below 1.5 in magnitude.
"""
from .native_linked_members import MemberCall

NAMES = frozenset({'fma', 'frexp', 'ldexp', 'modf', 'gamma', 'lgamma'})
NUMBERS = frozenset({'int', 'bool', 'int_bool', 'float'})
ARITY = {'fma': 3, 'frexp': 1, 'ldexp': 2, 'modf': 1, 'gamma': 1, 'lgamma': 1}


def _result(name):
    from .native_types import TupleType
    if name == 'frexp':return TupleType(('float', 'int'))
    if name == 'modf':return TupleType(('float', 'float'))
    return 'float'


def analyze(model, plan, node, name, positional, keywords, factory):
    from .native_classes import ClassUnsupported, shape, domain
    from .native_types import alternatives
    if keywords or len(positional) != ARITY[name]:
        error = (f'TypeError: math.{name}() takes no keyword arguments' if keywords else
                 f'TypeError: {name} expected {ARITY[name]} arguments, got {len(positional)}' if ARITY[name] > 1 else
                 f'TypeError: math.{name}() takes exactly one argument ({len(positional)} given)')
        return MemberCall(factory(_result(name)), error)
    for index, value in enumerate(positional):
        kind = shape(value)
        if kind is None:
            if not model.final:return MemberCall(factory())
        options = alternatives(kind) if kind is not None else (None,)
        if any(domain(option) not in NUMBERS for option in options):
            raise ClassUnsupported(node, f'math.{name} argument of this type needs the __float__/__index__ protocol or the TypeError path; int, bool and float values are implemented',
                                   types=(('argument', kind),), proof=f'math.{name} argument conversion')
    model.math_float_parts_required = True
    return MemberCall(factory(_result(name)))


def emit(emitter, node, name, record, positional):
    from .native_classes import Expression, shape
    from .native_unions import project, union_kind
    from .native_types import TupleType
    from .native import _string
    wanted = shape(record.result)
    if record.error:
        return Expression(emitter.at('Err::<' + emitter.rust_type(wanted) + ',String>(' + _string(record.error) + '.to_owned())', node), wanted)
    bigint = emitter.model.integer == 'bigint'

    def to_double(kind, code):
        value = Expression(code, kind)
        if kind == 'float':return emitter.scalar(value).code
        number = emitter.number(value)
        if bigint:
            return emitter.at('(' + number + ').ratio(&Int::exact_small(1)).map_err(|_|"OverflowError: int too large to convert to float".to_owned())', node)
        return '((' + number + ') as f64)'

    def exponent(kind, code):
        if kind == 'float':
            # math_ldexp_impl checks PyLong_Check(i) after converting x.
            return emitter.at('Err::<i128,String>("TypeError: Expected an int as second argument to ldexp.".to_owned())', node)
        number = emitter.number(Expression(code, kind))
        if bigint:
            held = emitter.fresh()
            return ('{let ' + held + '=' + number + ';match ' + held + '.to_i128(){Some(value)=>value.clamp(i32::MIN as i128-1,i32::MAX as i128+1),'
                    'None=>if ' + held + '.is_negative(){i32::MIN as i128-1}else{i32::MAX as i128+1}}}')
        return '((' + number + ') as i128).clamp(i32::MIN as i128-1,i32::MAX as i128+1)'

    def convert(value, function):
        return project(value.kind, value.code, lambda kind, code: function(kind, '(' + code + ').clone()')) if union_kind(value.kind) else function(value.kind, value.code)

    names = [emitter.fresh() for _ in positional]
    code = ''
    for index, (held, value) in enumerate(zip(names, positional)):
        if name == 'ldexp' and index == 1:code += 'let ' + held + ':i128=' + convert(value, exponent) + ';'
        else:code += 'let ' + held + ':f64=' + convert(value, to_double) + ';'
    if name in ('fma', 'ldexp', 'gamma', 'lgamma'):
        result = emitter.at('class_math_' + name + '(' + ','.join(names) + ')', node)
        return Expression('{' + code + emitter.coerce(Expression(result, 'float'), wanted, node) + '}', wanted)
    pair = emitter.fresh()
    code += 'let ' + pair + '=class_math_' + name + '(' + names[0] + ');'
    if name == 'frexp':
        second = 'Int::exact_small(' + pair + '.1 as i128)' if bigint else '(' + pair + '.1 as NativeInt)'
        raw = TupleType(('float', 'int'))
    else:
        second = pair + '.1'
        raw = TupleType(('float', 'float'))
    value = Expression('(' + pair + '.0,' + second + ')', raw)
    return Expression('{' + code + emitter.coerce(value, wanted, node) + '}', wanted)


RUNTIME = r'''
fn class_math_fma(x:f64,y:f64,z:f64)->Result<f64,String>{
 let r=x.mul_add(y,z);
 if r.is_finite(){return Ok(r);}
 if r.is_nan(){if !x.is_nan()&&!y.is_nan()&&!z.is_nan(){return Err("ValueError: invalid operation in fma".to_owned());}}
 else if x.is_finite()&&y.is_finite()&&z.is_finite(){return Err("OverflowError: overflow in fma".to_owned());}
 Ok(r)
}
fn class_math_scalbn(mut y:f64,mut n:i32)->f64{
 // musl scalbn: scaling by powers of two, with the subnormal step taken once to avoid double rounding.
 let big=f64::from_bits(0x7fe0000000000000);let small=f64::from_bits(0x0010000000000000)*f64::from_bits(0x4340000000000000);
 if n>1023{y*=big;n-=1023;if n>1023{y*=big;n-=1023;if n>1023{n=1023;}}}
 else if n< -1022{y*=small;n+=1022-53;if n< -1022{y*=small;n+=1022-53;if n< -1022{n= -1022;}}}
 y*f64::from_bits(((0x3ff+n) as u64)<<52)
}
fn class_math_ldexp(x:f64,exp:i128)->Result<f64,String>{
 if x==0.0||!x.is_finite(){return Ok(x);}
 if exp>i32::MAX as i128{return Err("OverflowError: math range error".to_owned());}
 if exp<i32::MIN as i128{return Ok(0.0f64.copysign(x));}
 let r=class_math_scalbn(x,exp as i32);
 if r.is_infinite(){return Err("OverflowError: math range error".to_owned());}
 Ok(r)
}
fn class_math_frexp(x:f64)->(f64,i64){
 if x==0.0||!x.is_finite(){return (x,0);}
 let bits=x.to_bits();let raw=((bits>>52)&0x7ff) as i64;
 if raw==0{let (m,e)=class_math_frexp(x*f64::from_bits(0x43f0000000000000));return (m,e-64);}
 (f64::from_bits((bits&0x800fffffffffffff)|(0x3fe<<52)),raw-0x3fe)
}
fn class_math_modf(x:f64)->(f64,f64){
 if x.is_infinite(){return (0.0f64.copysign(x),x);}
 if x.is_nan(){return (x,x);}
 let whole=x.trunc();
 ((x-whole).copysign(x),whole)
}
'''


GAMMA = r'''
const CLASS_LANCZOS_G:f64=6.024680040776729583740234375;
const CLASS_LANCZOS_G_MINUS_HALF:f64=5.524680040776729583740234375;
const CLASS_LANCZOS_NUM:[f64;13]=[23531376880.410759688572007674451636754734846804940,42919803642.649098768957899047001988850926355848959,
 35711959237.355668049440185451547166705960488635843,17921034426.037209699919755754458931112671403265390,6039542586.3520280050642916443072979210699388420708,
 1439720407.3117216736632230727949123939715485786772,248874557.86205415651146038641322942321632125127801,31426415.585400194380614231628318205362874684987640,
 2876370.6289353724412254090516208496135991145378768,186056.26539522349504029498971604569928220784236328,8071.6720023658162106380029022722506138218516325024,
 210.82427775157934587250973392071336271166969580291,2.5066282746310002701649081771338373386264310793408];
const CLASS_LANCZOS_DEN:[f64;13]=[0.0,39916800.0,120543840.0,150917976.0,105258076.0,45995730.0,13339535.0,2637558.0,357423.0,32670.0,1925.0,66.0,1.0];
const CLASS_GAMMA_INTEGRAL:[f64;23]=[1.0,1.0,2.0,6.0,24.0,120.0,720.0,5040.0,40320.0,362880.0,3628800.0,39916800.0,479001600.0,6227020800.0,87178291200.0,
 1307674368000.0,20922789888000.0,355687428096000.0,6402373705728000.0,121645100408832000.0,2432902008176640000.0,51090942171709440000.0,1124000727777607680000.0];
const CLASS_MATH_PI:f64=3.141592653589793238462643383279502884197;
const CLASS_MATH_LOGPI:f64=1.144729885849400174143427351353058711647;
fn class_lanczos_sum(x:f64)->f64{
 let(mut num,mut den)=(0.0f64,0.0f64);
 if x<5.0{for i in (0..13).rev(){num=num*x+CLASS_LANCZOS_NUM[i];den=den*x+CLASS_LANCZOS_DEN[i];}}
 else{for i in 0..13{num=num/x+CLASS_LANCZOS_NUM[i];den=den/x+CLASS_LANCZOS_DEN[i];}}
 num/den
}
fn class_m_sinpi(x:f64)->f64{
 let y=x.abs()%2.0;let n=(2.0*y).round() as i32;
 let r=match n{0=>(CLASS_MATH_PI*y).sin(),1=>(CLASS_MATH_PI*(y-0.5)).cos(),2=>(CLASS_MATH_PI*(1.0-y)).sin(),3=>-(CLASS_MATH_PI*(y-1.5)).cos(),_=>(CLASS_MATH_PI*(y-2.0)).sin()};
 1.0f64.copysign(x)*r
}
// errno: 0 none, 1 EDOM, 2 ERANGE (m_tgamma in Modules/mathmodule.c).
fn class_m_tgamma(x:f64)->(f64,u8){
 if !x.is_finite(){return if x.is_nan()||x>0.0{(x,0)}else{(f64::NAN,1)};}
 if x==0.0{return (f64::INFINITY.copysign(x),1);}
 if x==x.floor(){if x<0.0{return (f64::NAN,1);}if x<=23.0{return (CLASS_GAMMA_INTEGRAL[x as usize-1],0);}}
 let absx=x.abs();
 if absx<1e-20{let r=1.0/x;return (r,if r.is_infinite(){2}else{0});}
 if absx>200.0{return if x<0.0{(0.0/class_m_sinpi(x),0)}else{(f64::INFINITY,2)};}
 let y=absx+CLASS_LANCZOS_G_MINUS_HALF;
 let mut z=if absx>CLASS_LANCZOS_G_MINUS_HALF{let q=y-absx;q-CLASS_LANCZOS_G_MINUS_HALF}else{let q=y-CLASS_LANCZOS_G_MINUS_HALF;q-absx};
 z=z*CLASS_LANCZOS_G/y;
 let mut r;
 if x<0.0{
  r= -CLASS_MATH_PI/class_m_sinpi(absx)/absx*y.exp()/class_lanczos_sum(absx);
  r-=z*r;
  if absx<140.0{r/=y.powf(absx-0.5);}else{let sqrtpow=y.powf(absx/2.0-0.25);r/=sqrtpow;r/=sqrtpow;}
 }else{
  r=class_lanczos_sum(absx)/y.exp();
  r+=z*r;
  if absx<140.0{r*=y.powf(absx-0.5);}else{let sqrtpow=y.powf(absx/2.0-0.25);r*=sqrtpow;r*=sqrtpow;}
 }
 (r,if r.is_infinite(){2}else{0})
}
fn class_m_lgamma(x:f64)->(f64,u8){
 if !x.is_finite(){return if x.is_nan(){(x,0)}else{(f64::INFINITY,0)};}
 if x==x.floor()&&x<=2.0{return if x<=0.0{(f64::INFINITY,1)}else{(0.0,0)};}
 let absx=x.abs();
 if absx<1e-20{return (-absx.ln(),0);}
 let mut r=class_lanczos_sum(absx).ln()-CLASS_LANCZOS_G;
 r+=(absx-0.5)*((absx+CLASS_LANCZOS_G-0.5).ln()-1.0);
 if x<0.0{r=CLASS_MATH_LOGPI-class_m_sinpi(absx).abs().ln()-absx.ln()-r;}
 (r,if r.is_infinite(){2}else{0})
}
// math_1a with an error message: EDOM names the argument, ERANGE overflows unless |r| < 1.5.
fn class_math_1a(x:f64,(r,errno):(f64,u8))->Result<f64,String>{
 match errno{
  1=>Err(format!("ValueError: expected a noninteger or positive integer, got {}",ClassDisplay::class_repr(&x))),
  2 if r.abs()>=1.5=>Err("OverflowError: math range error".to_owned()),
  _=>Ok(r),
 }
}
fn class_math_gamma(x:f64)->Result<f64,String>{class_math_1a(x,class_m_tgamma(x))}
fn class_math_lgamma(x:f64)->Result<f64,String>{class_math_1a(x,class_m_lgamma(x))}
'''


def runtime(model):
    return RUNTIME + GAMMA if getattr(model, 'math_float_parts_required', False) else ''
