"""math.isclose(a, b, *, rel_tol=1e-09, abs_tol=0.0) on int, bool and float values.

Arguments convert to binary64 in parameter order (huge bigint values raise
float()'s OverflowError), negative tolerances raise ValueError, and the
comparison follows CPython's math_isclose_impl: equal values are close,
infinities are close only to themselves, and otherwise the difference is
compared with both relative bounds and the absolute bound.
"""
from .native_linked_members import MemberCall

NUMBERS = frozenset({'int', 'bool', 'int_bool', 'float'})
TOLERANCES = ('rel_tol', 'abs_tol')


def analyze(model, plan, node, positional, keywords, environment, factory):
    from .native_classes import ClassUnsupported, shape, domain
    names = [name for name, _ in keywords]
    if len(positional) != 2 or any(name not in TOLERANCES for name in names) or len(set(names)) != len(names):
        raise ClassUnsupported(node, 'this math.isclose binding is not implemented; two positional values and rel_tol/abs_tol keywords are', proof='math.isclose argument binding')
    for value in list(positional) + [value for _, value in keywords]:
        tag = domain(shape(value))
        if tag is None and not model.final:return MemberCall(factory())
        if tag not in NUMBERS:
            raise ClassUnsupported(node, 'math.isclose argument of this type needs the __float__/__index__ protocol or the TypeError path; int, bool and float values are implemented', types=(('argument', shape(value)),), proof='math.isclose argument conversion')
    model.math_isclose_required = True
    return MemberCall(factory('bool'))


def emit(emitter, node, positional, keywords):
    from .native_classes import Expression
    bigint = emitter.model.integer == 'bigint'

    def to_double(value):
        if value.kind == 'float':return emitter.scalar(value).code
        number = emitter.number(value)
        if bigint:
            return emitter.at('(' + number + ').ratio(&Int::exact_small(1)).map_err(|_|"OverflowError: int too large to convert to float".to_owned())', node)
        return '((' + number + ') as f64)'

    names = [emitter.fresh() for _ in range(4)]
    values = list(positional) + [keywords.get(name) for name in TOLERANCES]
    defaults = ('', '', '1e-09', '0.0')
    code = ''
    for name, value, default in zip(names, values, defaults):
        code += 'let ' + name + ':f64=' + (default if value is None else to_double(value)) + ';'
    return Expression('{' + code + emitter.at('class_math_isclose(' + ','.join(names) + ')', node) + '}', 'bool')


RUNTIME = r'''
fn class_math_isclose(a:f64,b:f64,rel_tol:f64,abs_tol:f64)->Result<bool,String>{
 if rel_tol<0.0||abs_tol<0.0{return Err("ValueError: tolerances must be non-negative".to_owned());}
 if a==b{return Ok(true);}
 if a.is_infinite()||b.is_infinite(){return Ok(false);}
 let diff=(b-a).abs();
 Ok(diff<=(rel_tol*b).abs()||diff<=(rel_tol*a).abs()||diff<=abs_tol)
}
'''


def runtime(model):
    return RUNTIME if getattr(model, 'math_isclose_required', False) else ''
