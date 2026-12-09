"""Immutable binary64 complex leaves and ordered additive conversions."""
import ast


def additive(emitter,operator,left,right,node,wanted):
    if not isinstance(operator,(ast.Add,ast.Sub))or 'complex'not in{left.kind,right.kind}:return None
    numeric={'int','bool','int_bool','float','complex'}
    if left.kind not in numeric or right.kind not in numeric:return None
    from .native_classes import Expression
    from .native_float_constructor import frame_value
    emitter.model.complex_values_required=True
    def convert(value):
        if value.kind=='complex':return value
        code=emitter.scalar(value).code if value.kind=='float'else frame_value(emitter,value,node)
        return Expression(code,'float')
    before,first=emitter.capture(convert(left));more,second=emitter.capture(convert(right))
    symbol='+'if isinstance(operator,ast.Add)else'-'
    real=lambda value:value.code+'.real'if value.kind=='complex'else value.code
    if first.kind==second.kind=='complex':imag=first.code+'.imag'+symbol+second.code+'.imag'
    elif first.kind=='complex':imag=first.code+'.imag'
    else:imag=('-'if isinstance(operator,ast.Sub)else'')+second.code+'.imag'
    value=Expression('NativeComplex{real:'+real(first)+symbol+real(second)+',imag:'+imag+'}','complex')
    return Expression('{'+before+more+emitter.coerce(value,wanted,node)+'}',wanted)

def multiplicative(emitter,operator,left,right,node,wanted):
    """complex * and / with CPython 3.14's mixed-mode rules (Objects/complexobject.c).

    Two complex operands use _Py_c_prod/_Py_c_quot; a real operand (int via
    PyLong_AsDouble, or float) scales each component (_Py_cr_prod, _Py_cr_quot)
    or divides through _Py_rc_quot, so its zero imaginary part never takes part.
    """
    if not isinstance(operator,(ast.Mult,ast.Div))or 'complex'not in{left.kind,right.kind}:return None
    numeric={'int','bool','int_bool','float','complex'}
    if left.kind not in numeric or right.kind not in numeric:return None
    from .native_classes import Expression
    from .native_float_constructor import frame_value
    emitter.model.complex_values_required=True
    emitter.model.complex_multiplicative_required=True
    def convert(value):
        if value.kind=='complex':return value
        code=emitter.scalar(value).code if value.kind=='float'else frame_value(emitter,value,node)
        return Expression(code,'float')
    before,first=emitter.capture(convert(left));more,second=emitter.capture(convert(right))
    a,b=emitter.fresh(),emitter.fresh()
    setup='let '+a+'='+first.code+';let '+b+'='+second.code+';'
    if isinstance(operator,ast.Mult):
        if first.kind==second.kind=='complex':code='native_complex_product('+a+','+b+')'
        elif first.kind=='complex':code='NativeComplex{real:'+a+'.real*'+b+',imag:'+a+'.imag*'+b+'}'
        else:code='NativeComplex{real:'+b+'.real*'+a+',imag:'+b+'.imag*'+a+'}'
    else:
        if first.kind==second.kind=='complex':call='native_complex_quotient('+a+','+b+')'
        elif first.kind=='complex':call='native_complex_real_quotient('+a+','+b+')'
        else:call='native_real_complex_quotient('+a+','+b+')'
        code=emitter.at(call,node)
    value=Expression('{'+setup+code+'}','complex')
    return Expression('{'+before+more+emitter.coerce(value,wanted,node)+'}',wanted)


def multiplicative_runtime(model):
    if not getattr(model,'complex_multiplicative_required',False):return ''
    from .native_complex_powers import RUNTIME as POWERS
    product='' if getattr(model,'complex_power_required',False)else POWERS[:POWERS.index('fn native_complex_reciprocal')]
    return product+QUOTIENTS


QUOTIENTS=r'''
fn native_complex_quotient(a:NativeComplex,b:NativeComplex)->Result<NativeComplex,String>{
 let abs_breal=b.real.abs();let abs_bimag=b.imag.abs();
 let mut r=if abs_breal>=abs_bimag{
  if abs_breal==0.0{return Err("ZeroDivisionError: division by zero".to_owned());}
  let ratio=b.imag/b.real;let denom=b.real+b.imag*ratio;
  NativeComplex{real:(a.real+a.imag*ratio)/denom,imag:(a.imag-a.real*ratio)/denom}
 }else if abs_bimag>=abs_breal{
  let ratio=b.real/b.imag;let denom=b.real*ratio+b.imag;
  NativeComplex{real:(a.real*ratio+a.imag)/denom,imag:(a.imag*ratio-a.real)/denom}
 }else{NativeComplex{real:f64::NAN,imag:f64::NAN}};
 if r.real.is_nan()&&r.imag.is_nan(){
  if (a.real.is_infinite()||a.imag.is_infinite())&&b.real.is_finite()&&b.imag.is_finite(){
   let x=(if a.real.is_infinite(){1.0_f64}else{0.0}).copysign(a.real);let y=(if a.imag.is_infinite(){1.0_f64}else{0.0}).copysign(a.imag);
   r=NativeComplex{real:f64::INFINITY*(x*b.real+y*b.imag),imag:f64::INFINITY*(y*b.real-x*b.imag)};
  }else if (abs_breal.is_infinite()||abs_bimag.is_infinite())&&a.real.is_finite()&&a.imag.is_finite(){
   let x=(if b.real.is_infinite(){1.0_f64}else{0.0}).copysign(b.real);let y=(if b.imag.is_infinite(){1.0_f64}else{0.0}).copysign(b.imag);
   r=NativeComplex{real:0.0*(a.real*x+a.imag*y),imag:0.0*(a.imag*x-a.real*y)};
  }
 }Ok(r)
}
fn native_complex_real_quotient(a:NativeComplex,b:f64)->Result<NativeComplex,String>{
 if b==0.0{return Err("ZeroDivisionError: division by zero".to_owned());}
 Ok(NativeComplex{real:a.real/b,imag:a.imag/b})
}
fn native_real_complex_quotient(a:f64,b:NativeComplex)->Result<NativeComplex,String>{
 let abs_breal=b.real.abs();let abs_bimag=b.imag.abs();
 let mut r=if abs_breal>=abs_bimag{
  if abs_breal==0.0{return Err("ZeroDivisionError: division by zero".to_owned());}
  let ratio=b.imag/b.real;let denom=b.real+b.imag*ratio;
  NativeComplex{real:a/denom,imag:(-a*ratio)/denom}
 }else if abs_bimag>=abs_breal{
  let ratio=b.real/b.imag;let denom=b.real*ratio+b.imag;
  NativeComplex{real:(a*ratio)/denom,imag:(-a)/denom}
 }else{NativeComplex{real:f64::NAN,imag:f64::NAN}};
 if r.real.is_nan()&&r.imag.is_nan()&&a.is_finite()&&(abs_breal.is_infinite()||abs_bimag.is_infinite()){
  let x=(if b.real.is_infinite(){1.0_f64}else{0.0}).copysign(b.real);let y=(if b.imag.is_infinite(){1.0_f64}else{0.0}).copysign(b.imag);
  r=NativeComplex{real:0.0*(a*x),imag:0.0*(-a*y)};
 }Ok(r)
}
'''

RUNTIME=r'''
#[derive(Clone,Copy,Debug)]
struct NativeComplex{real:f64,imag:f64}
impl NativeComplex{
    fn is_true(&self)->bool{self.real!=0.0||self.imag!=0.0}
}
fn native_complex_component(value:f64)->String{
    let mut text=native_float_text(value);
    if text.ends_with(".0"){text.truncate(text.len()-2);}
    text
}
fn native_complex_text(value:&NativeComplex)->String{
    if value.real==0.0&&!value.real.is_sign_negative(){return format!("{}j",native_complex_component(value.imag));}
    let negative=value.imag.is_sign_negative()&&!value.imag.is_nan();
    format!("({}{}{}j)",native_complex_component(value.real),if negative{"-"}else{"+"},native_complex_component(value.imag.abs()))
}
'''
