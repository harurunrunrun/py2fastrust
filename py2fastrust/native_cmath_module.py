"""``cmath.phase`` (Modules/cmathmodule.c, CPython 3.14).

The argument is converted with PyComplex_AsCComplex: a complex keeps both
parts, a float or int (PyLong_AsDouble, OverflowError when too large) becomes a
real part with a zero imaginary part. c_atan2 then special-cases NaNs,
infinities and signed zeros before calling atan2.
"""
from dataclasses import dataclass

NAMES = frozenset({'phase'})


@dataclass
class CmathCall:
    result: object
    error: str | None = None


class CmathAdapter:
    NAMES = NAMES
    TYPES = frozenset()

    @staticmethod
    def member_type_name(name):
        return 'builtin_function_or_method'

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported, shape, domain
        from .native_types import EMPTY, alternatives
        error = None
        if keywords:error = 'TypeError: cmath.phase() takes no keyword arguments'
        elif len(positional) != 1:error = 'TypeError: cmath.phase() takes exactly one argument (' + str(len(positional)) + ' given)'
        if error:return CmathCall(factory(EMPTY), error)
        for kind in alternatives(shape(positional[0])) or ():
            if domain(kind) == 'object':
                raise ClassUnsupported(node, 'cmath.phase() of a source object needs its __complex__/__float__/__index__ conversion; builtin numbers are implemented',
                                       types=(('z', kind),), proof='cmath argument conversion protocol')
        model.native_cmath_required = True
        return CmathCall(factory('float'))

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native_classes import Expression, shape
        from .native_unions import union_kind, project
        from .native_class_builtins import _type_name
        from .native_float_constructor import frame_value
        from .native_float_identity import wrap
        from .native import _string
        wanted = shape(record.result)
        if record.error:
            return Expression(emitter.at('Err::<' + emitter.rust_type(wanted) + ',String>(' + _string(record.error) + '.to_owned())', node), wanted)

        def branch(kind, code):
            value = Expression('(' + code + ').clone()', kind)
            if kind == 'complex':
                held = emitter.fresh()
                angle = '{let ' + held + '=' + value.code + ';class_cmath_atan2(' + held + '.real,' + held + '.imag)}'
            elif kind in {'int', 'bool', 'int_bool', 'float'}:
                real = emitter.scalar(value).code if kind == 'float' else frame_value(emitter, value, node)
                angle = 'class_cmath_atan2(' + real + ',0.0)'
            else:
                message = 'format!("TypeError: must be real number, not {}",' + _type_name(emitter, value, node) + ')'
                return emitter.at('Err::<' + emitter.rust_type(wanted) + ',String>(' + message + ')', node)
            return emitter.coerce(Expression(wrap(emitter, angle, node), 'float'), wanted, node)
        value = positional[0]
        return Expression(project(value.kind, value.code, branch) if union_kind(value.kind) else branch(value.kind, value.code), wanted)


RUNTIME = r'''
fn class_cmath_atan2(real:f64,imag:f64)->f64{
 if real.is_nan()||imag.is_nan(){return f64::NAN;}
 if imag.is_infinite(){
  if real.is_infinite(){
   return if real.is_sign_positive(){(0.25*std::f64::consts::PI).copysign(imag)}else{(0.75*std::f64::consts::PI).copysign(imag)};
  }
  return (0.5*std::f64::consts::PI).copysign(imag);
 }
 if real.is_infinite(){
  return if real.is_sign_positive(){0.0_f64.copysign(imag)}else{std::f64::consts::PI.copysign(imag)};
 }
 imag.atan2(real)
}
'''


def runtime(model):
    return RUNTIME if getattr(model, 'native_cmath_required', False) else ''
