"""math.sumprod(p, q) over int, bool and float items (CPython 3.14 math_sumprod_impl).

Both iterables advance together and unequal lengths raise ValueError. Integer
and boolean pairs sum exactly, as CPython's int and generic paths do. When
either iterable yields floats every pair takes CPython's float path: products
accumulate in a TripleLength total with error-free dl_mul/dl_sum steps until a
partial total stops being finite; then the rounded partial total is added to
the int 0 start and later pairs use ordinary float multiplication and
addition. An empty input returns int 0. Items whose type is an int-or-float
union dispatch per pair at run time through the same int, float and generic
path order.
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
    mixed: bool = False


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
    from .native_types import alternatives
    for kind in kinds:
        if kind is None and not model.final:return SumprodCall(factory(), tuple(iterators), False)
        if isinstance(kind, EmptyType):continue
        if not all(part in NUMBERS or isinstance(part, EmptyType) for part in alternatives(kind)):
            raise ClassUnsupported(node, 'math.sumprod over these items needs the generic __mul__/__add__ protocol; int, bool and float items are implemented', types=(('items', kind),), proof='math.sumprod item protocol')
    if any(len(alternatives(kind)) > 1 for kind in kinds if kind is not None and not isinstance(kind, EmptyType)):
        result = factory()
        model.contribute(result, Cell('float'), node)
        model.contribute(result, Cell('int'), node)
        model.math_sumprod_required = True
        model.exceptions.require(node)
        return SumprodCall(result, tuple(iterators), True, mixed=True)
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
    if record.mixed:
        return _emit_mixed(emitter, node, wanted, code, pulls, left, right, mismatch, to_double)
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


def _emit_mixed(emitter, node, wanted, code, pulls, left, right, mismatch, to_double):
    """Per-pair dispatch of CPython's int path, float path and generic path.

    The int path consumes leading pairs of two exact ints. The first other
    pair disables it for good; float/float, float/int and float/bool pairs
    then accumulate in the TripleLength total until a pair is not a float
    pair or the total stops being finite. That pair and every later one use
    PyNumber_Multiply/PyNumber_Add on the running total.
    """
    from .native_classes import Expression
    from .native_types import EmptyType
    from .native_unions import project
    phase, integer, floating, triple, used = (emitter.fresh() for _ in range(5))
    code += ('let mut ' + phase + ':u8=0;let mut ' + integer + ':NativeInt=' + emitter.literal(0) + ';let mut ' + floating
             + ':Option<f64>=None;let mut ' + triple + '=ClassTripleLength::zero();let mut ' + used + '=false;')

    def int_value(member, kind):
        return Expression(emitter.number(Expression(member, kind)), 'int')

    def add_float(value):
        # total + float: an int total converts to float first (int.__add__ defers to float.__radd__).
        held = emitter.fresh()
        return ('{let ' + held + ':f64=' + value + ';' + floating + '=Some(match ' + floating + '{Some(total)=>total+' + held
                + ',None=>' + to_double(integer + '.clone()', 'int') + '+' + held + '});}')

    def generic(a, x, b, y):
        if 'float' in {a, b}:
            return add_float('(' + to_double(x, a) + ')*(' + to_double(y, b) + ')')
        product = emitter.numeric.binary(ast.Mult(), int_value(x, a), int_value(y, b), node)
        term = emitter.fresh()
        return ('{let ' + term + '=' + emitter.coerce(product, 'int', node) + ';match ' + floating + '{Some(total)=>{' + floating + '=Some(total+'
                + to_double(term + '.clone()', 'int') + ');}None=>{' + integer + '=' + emitter.coerce(
                    emitter.numeric.binary(ast.Add(), Expression(integer + '.clone()', 'int'), Expression(term, 'int'), node), 'int', node) + ';}}}')

    def finalize():
        return 'if ' + used + '{' + used + '=false;' + add_float(triple + '.to_double()') + '}'

    def pair(a, x, b, y):
        if isinstance(a, EmptyType):return 'match ' + x + '{}'
        if isinstance(b, EmptyType):return 'match ' + y + '{}'
        x, y = '(' + x + ').clone()', '(' + y + ').clone()'
        step = ''
        if a == b == 'int':
            product = emitter.numeric.binary(ast.Mult(), int_value(x, a), int_value(y, b), node)
            added = emitter.numeric.binary(ast.Add(), Expression(integer + '.clone()', 'int'), product, node)
            step += 'if ' + phase + '==0{' + integer + '=' + emitter.coerce(added, 'int', node) + ';continue;}'
        step += 'if ' + phase + '==0{' + phase + '=1;}'
        if 'float' in {a, b}:
            fp, fq, held = emitter.fresh(), emitter.fresh(), emitter.fresh()
            def convert(kind, member):
                if kind == 'float':return 'Some(' + emitter.scalar(Expression(member, 'float')).code + ')'
                number = emitter.number(Expression(member, kind))
                if emitter.model.integer == 'bigint':return '(' + number + ').ratio(&Int::exact_small(1)).ok()'
                return 'Some((' + number + ') as f64)'
            step += ('if ' + phase + '==1{if let (Some(' + fp + '),Some(' + fq + '))=(' + convert(a, x) + ',' + convert(b, y) + '){let ' + held + '='
                     + triple + '.fma(' + fp + ',' + fq + ');if ' + held + '.hi.is_finite(){' + triple + '=' + held + ';' + used + '=true;continue;}}}')
        step += 'if ' + phase + '==1{' + phase + '=2;' + finalize() + '}'
        return '{' + step + generic(a, x, b, y) + '}'

    action = project(pulls[0].kind, left, lambda a, x: project(pulls[1].kind, right, lambda b, y: pair(a, x, b, y)))
    code += ('loop{match ((' + pulls[0].code + '),(' + pulls[1].code + ')){(None,None)=>break,(Some(' + left + '),Some(' + right + '))=>{'
             + action + '}_=>{' + mismatch + ';}}}')
    code += finalize()
    result = ('match ' + floating + '{Some(total)=>' + emitter.coerce(Expression(_wrap(emitter, 'total', node), 'float'), wanted, node)
              + ',None=>' + emitter.coerce(Expression(integer, 'int'), wanted, node) + '}')
    return Expression('{' + code + result + '}', wanted)


def _wrap(emitter, code, node):
    from .native_float_identity import wrap
    return wrap(emitter, code, node)


RUNTIME = r'''
fn class_dl_sum(a:f64,b:f64)->(f64,f64){let x=a+b;let z=x-a;(x,(a-(x-z))+(b-z))}
fn class_dl_mul(x:f64,y:f64)->(f64,f64){let z=x*y;(z,x.mul_add(y,-z))}
#[derive(Clone,Copy)]
struct ClassTripleLength{hi:f64,lo:f64,tiny:f64}
impl ClassTripleLength{
 fn zero()->Self{ClassTripleLength{hi:0.0,lo:0.0,tiny:0.0}}
 fn fma(&self,x:f64,y:f64)->Self{
  let pr=class_dl_mul(x,y);let sm=class_dl_sum(self.hi,pr.0);let r1=class_dl_sum(self.lo,pr.1);let r2=class_dl_sum(r1.0,sm.1);
  ClassTripleLength{hi:sm.0,lo:r2.0,tiny:self.tiny+r1.1+r2.1}
 }
 fn to_double(&self)->f64{let last=class_dl_sum(self.lo,self.hi);self.tiny+last.1+last.0}
}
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
