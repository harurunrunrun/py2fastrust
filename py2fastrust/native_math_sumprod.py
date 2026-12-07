"""math.sumprod(p, q) over int, bool and float items (CPython 3.14 math_sumprod_impl).

Both iterables advance together and unequal lengths raise ValueError. Integer
and boolean pairs sum exactly, as CPython's int and generic paths do. When
either iterable yields floats every pair takes CPython's float path: products
accumulate in a TripleLength total with error-free dl_mul/dl_sum steps until a
partial total stops being finite; then the rounded partial total is added to
the int 0 start and later pairs use ordinary float multiplication and
addition. An empty input returns int 0.
"""
import ast
from dataclasses import dataclass

NUMBERS = frozenset({'int', 'bool', 'float'})


@dataclass(frozen=True)
class SumprodCall:
    result: object
    iterators: tuple
    floating: bool
    error: str | None = None


def analyze(model, plan, node, positional, keywords, environment, factory):
    from .native_classes import Cell, ClassUnsupported, shape
    from .native_types import EmptyType
    if keywords or len(positional) != 2 or any(isinstance(argument, ast.Starred) for argument in node.args):
        raise ClassUnsupported(node, 'this math.sumprod binding needs the TypeError path; two positional iterables are implemented', proof='math.sumprod argument binding')
    iterators, kinds = [], []
    for index, value in enumerate(positional):
        iterator = model.iterators.source(plan, node, value, ('math_sumprod', index), environment=environment)
        item = shape(model.iterators.demand(plan, node, Cell(iterator), environment))
        iterators.append(iterator)
        kinds.append(item)
    for kind in kinds:
        if kind is None and not model.final:return factory()
        if isinstance(kind, EmptyType):continue
        if kind not in NUMBERS:
            raise ClassUnsupported(node, 'math.sumprod over these items needs the generic __mul__/__add__ protocol or mixed-type item dispatch; homogeneous int, bool and float items are implemented', types=(('items', kind),), proof='math.sumprod item protocol')
    floating = 'float' in kinds
    if not floating:return SumprodCall(factory('int'), tuple(iterators), False)
    result = factory()
    model.contribute(result, Cell('float'), node)
    model.contribute(result, Cell('int'), node)
    model.math_sumprod_required = True
    return SumprodCall(result, tuple(iterators), True)


def emit(emitter, node, record, positional):
    from .native_classes import Expression, shape
    from .native_types import EmptyType
    wanted = shape(record.result)
    code, pulls = '', []
    for value, iterator in zip(positional, record.iterators):
        before, cursor = emitter.capture(emitter.model.iterators.construct(emitter, node, value, kind=iterator))
        code += before
        pulls.append(emitter.model.iterators.pull(emitter, node, cursor))
    left, right = emitter.fresh(), emitter.fresh()
    mismatch = emitter.at('Err::<(),String>("ValueError: Inputs are not the same length".to_owned())', node)
    bigint = emitter.model.integer == 'bigint'

    def to_double(member, kind):
        if kind == 'float':return emitter.scalar(Expression(member, 'float')).code
        number = emitter.number(Expression(member, kind))
        if bigint:
            return emitter.at('(' + number + ').ratio(&Int::exact_small(1)).map_err(|_|"OverflowError: int too large to convert to float".to_owned())', node)
        return '((' + number + ') as f64)'

    empty = any(isinstance(pull.kind, EmptyType) for pull in pulls)
    if record.floating:
        state, seen = emitter.fresh(), emitter.fresh()
        code += 'let mut ' + state + '=ClassSumprod::new();let mut ' + seen + '=false;'
        action = ('match ' + left + '{}' if empty else
                  seen + '=true;{let x:f64=' + to_double(left, pulls[0].kind) + ';let y:f64=' + to_double(right, pulls[1].kind) + ';' + state + '.add(x,y);}')
        from .native_float_identity import wrap
        total = wrap(emitter, state + '.finish()', node)
        finish = ('if ' + seen + '{' + emitter.coerce(Expression(total, 'float'), wanted, node) + '}else{'
                  + emitter.coerce(Expression(emitter.literal(0), 'int', 0), wanted, node) + '}')
    else:
        total = emitter.fresh()
        code += 'let mut ' + total + ':NativeInt=' + emitter.literal(0) + ';'
        if empty:action = 'match ' + left + '{}'
        else:
            factors = [Expression(emitter.number(Expression(name, pull.kind)), 'int') for name, pull in zip((left, right), pulls)]
            product = emitter.numeric.binary(ast.Mult(), factors[0], factors[1], node)
            added = emitter.numeric.binary(ast.Add(), Expression(total + '.clone()', 'int'), product, node)
            action = total + '=' + emitter.coerce(added, 'int', node) + ';'
        finish = total
    code += ('loop{match ((' + pulls[0].code + '),(' + pulls[1].code + ')){(None,None)=>break,(Some(' + left + '),Some(' + right + '))=>{'
             + action + '}_=>{' + mismatch + ';}}}')
    return Expression('{' + code + finish + '}', wanted)


RUNTIME = r'''
fn class_dl_sum(a:f64,b:f64)->(f64,f64){let x=a+b;let z=x-a;(x,(a-(x-z))+(b-z))}
fn class_dl_mul(x:f64,y:f64)->(f64,f64){let z=x*y;(z,x.mul_add(y,-z))}
struct ClassSumprod{total:f64,enabled:bool,used:bool,hi:f64,lo:f64,tiny:f64}
impl ClassSumprod{
 fn new()->Self{ClassSumprod{total:0.0,enabled:true,used:false,hi:0.0,lo:0.0,tiny:0.0}}
 fn rounded(&self)->f64{let last=class_dl_sum(self.lo,self.hi);self.tiny+last.1+last.0}
 fn add(&mut self,x:f64,y:f64){
  if self.enabled{
   let pr=class_dl_mul(x,y);let sm=class_dl_sum(self.hi,pr.0);let r1=class_dl_sum(self.lo,pr.1);let r2=class_dl_sum(r1.0,sm.1);
   if sm.0.is_finite(){self.tiny=self.tiny+r1.1+r2.1;self.hi=sm.0;self.lo=r2.0;self.used=true;return;}
   self.enabled=false;
   if self.used{self.total=self.total+self.rounded();self.used=false;}
  }
  self.total=self.total+x*y;
 }
 fn finish(&self)->f64{if self.enabled&&self.used{self.total+self.rounded()}else{self.total}}
}
'''


def runtime(model):
    return RUNTIME if getattr(model, 'math_sumprod_required', False) else ''
