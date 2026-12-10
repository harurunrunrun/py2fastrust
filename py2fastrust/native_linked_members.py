"""Captured member adapters used by independently scoped compiled modules."""
from dataclasses import dataclass


@dataclass(frozen=True)
class MemberCall:
    result: object
    error: str|None=None


class MathAdapter:
    from .native_math_exports import FUNCTION_NAMES as NAMES

    @staticmethod
    def analyze(model,plan,node,identity,normalized_call,positional,keywords,environment,*,factory):
        from .native_math_calls import analyze, NAMES as implemented
        if identity.name=='prod':return _analyze_prod(model,plan,node,positional,keywords,environment,factory)
        if identity.name=='isclose':
            from .native_math_isclose import analyze as analyze_isclose
            return analyze_isclose(model,plan,node,positional,keywords,environment,factory)
        if identity.name in {'ceil','floor','trunc'}and len(positional)==1 and not keywords:
            from .native_classes import shape
            from .native_numeric_slots import applies,analyze_values_for
            if applies(model,identity.name,shape(positional[0])):
                return MemberCall(analyze_values_for(model,plan,node,identity.name,positional[0],[],environment,factory=factory))
        from .native_math_float_parts import NAMES as float_part_names
        if identity.name in float_part_names:
            from .native_math_float_parts import analyze as analyze_float_parts
            return analyze_float_parts(model,plan,node,identity.name,positional,keywords,factory)
        from .native_math_accuracy import NAMES as accuracy_names
        if identity.name in accuracy_names:
            from .native_math_accuracy import analyze as analyze_accuracy
            return analyze_accuracy(model,plan,node,identity.name,positional,keywords,environment,factory)
        if identity.name=='sumprod':
            from .native_math_sumprod import analyze as analyze_sumprod
            return analyze_sumprod(model,plan,node,positional,keywords,environment,factory)
        if identity.name not in implemented:
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,'math.'+identity.name+' is a canonical exported function, but its native operation and argument protocol are not implemented',
                                   proof='native implementation of math.'+identity.name)
        return MemberCall(analyze(model,plan,node,identity,positional,keywords,environment,factory=factory))

    @staticmethod
    def emit(emitter,node,identity,record,positional,keywords):
        if identity.name=='prod':return _emit_prod(emitter,node,record,positional,dict(keywords))
        if identity.name=='isclose':
            from .native_math_isclose import emit as emit_isclose
            return emit_isclose(emitter,node,positional,dict(keywords))
        from .native_numeric_slots import _sites as numeric_slot_sites
        if (emitter.plan.index,id(node))in numeric_slot_sites(emitter.model):
            from .native_classes import shape
            from .native_numeric_slots import emit_values_for
            return emit_values_for(emitter,node,positional[0],[],shape(record.result))
        from .native_math_float_parts import NAMES as float_part_names
        if identity.name in float_part_names:
            from .native_math_float_parts import emit as emit_float_parts
            return emit_float_parts(emitter,node,identity.name,record,positional)
        from .native_math_accuracy import NAMES as accuracy_names
        if identity.name in accuracy_names:
            from .native_math_accuracy import emit as emit_accuracy
            return emit_accuracy(emitter,node,identity.name,record,positional,dict(keywords))
        if identity.name=='sumprod':
            from .native_math_sumprod import emit as emit_sumprod
            return emit_sumprod(emitter,node,record,positional)
        from .native_math_calls import emit
        return emit(emitter,node,identity,positional,dict(keywords))


@dataclass(frozen=True)
class ProdCall:
    result: object
    iterator: object
    error: str|None=None


def _analyze_prod(model,plan,node,positional,keywords,environment,factory):
    """math.prod(iterable, *, start=1): result = start; result *= item for each item.

    Integer and boolean items and starts multiply exactly in the selected
    integer mode; an empty iterable returns start. Float operands make the
    result type depend on emptiness and stay a positioned diagnostic."""
    from .native_classes import Cell,ClassUnsupported,shape
    from .native_types import alternatives
    names=[name for name,_ in keywords]
    if len(positional)!=1 or any(name!='start'for name in names):
        raise ClassUnsupported(node,'this math.prod binding is not implemented; one iterable and an optional start keyword are',proof='math.prod argument binding')
    iterator=model.iterators.source(plan,node,positional[0],('math_prod',),environment=environment)
    item=model.iterators.demand(plan,node,Cell(iterator),environment)
    start=dict(keywords).get('start',Cell('int'))
    from .native_types import EmptyType
    for value in(item,start):
        kinds=alternatives(shape(value))
        if model.final and kinds and not all(kind in {'int','bool','int_bool','float'}for kind in kinds if kind is not None):
            if not isinstance(shape(value),EmptyType):
                raise ClassUnsupported(node,'math.prod over these values needs the generic __mul__ protocol; integer, boolean and float items and starts are implemented',types=(('value',shape(value)),),proof='math.prod multiplication protocol')
    starts=set(alternatives(shape(start))or())
    # An empty iterable returns start itself, so a bool start keeps its type until a multiplication.
    boolean=bool(starts&{'bool','int_bool'})
    floating='float'in set(alternatives(shape(item))or())
    if 'float'in starts:
        if starts!={'float'}:
            raise ClassUnsupported(node,'math.prod with a start that may be int or float needs a per-branch accumulator; int and float starts are implemented separately',types=(('start',shape(start)),),proof='math.prod multiplication protocol')
        return ProdCall(factory('float'),iterator)
    if floating:
        if boolean:
            raise ClassUnsupported(node,'math.prod with a bool start and float items needs a bool|int|float result carrier; int starts are implemented',types=(('start',shape(start)),),proof='math.prod multiplication protocol')
        # math_prod_impl switches to float multiplication at the first float item; an empty
        # iterable (or only integral items) keeps the int result.
        from .native_types import union_type
        return ProdCall(factory(union_type('int','float')),iterator)
    return ProdCall(factory('int_bool'if boolean else'int'),iterator)


def _emit_prod(emitter,node,record,positional,keywords):
    import ast
    from .native_classes import Expression
    from .native_types import EmptyType
    total,member=emitter.fresh(),emitter.fresh()
    start=keywords.get('start',Expression(emitter.literal(1),'int',1))
    from .native_types import alternatives
    wanted=emitter.kind(node)
    if 'float'in(alternatives(wanted)or(wanted,)):return _emit_float_prod(emitter,node,record,positional,start,wanted)
    code='let mut '+total+'='+emitter.coerce(start,'int',node)+';'
    before,cursor=emitter.capture(emitter.model.iterators.construct(emitter,node,positional[0],kind=record.iterator))
    code+=before
    pulled=emitter.model.iterators.pull(emitter,node,cursor)
    if isinstance(pulled.kind,EmptyType):action='match '+member+'{}'
    else:
        product=emitter.numeric.binary(ast.Mult(),emitter.scalar(Expression(total+'.clone()','int')),emitter.scalar(Expression(member,pulled.kind)),node)
        action=total+'='+emitter.coerce(product,'int',node)+';'
    keeps_start=start.kind in {'bool','int_bool'}
    if keeps_start:
        original,touched=emitter.fresh(),emitter.fresh()
        code='let '+original+'=('+start.code+').clone();let mut '+touched+'=false;'+code.replace('='+emitter.coerce(start,'int',node)+';','='+emitter.coerce(Expression(original+'.clone()',start.kind),'int',node)+';',1)
        action=touched+'=true;'+action
    code+='loop{let Some('+member+')=('+pulled.code+')else{break;};'+action+'}'
    if keeps_start:
        initial=emitter.coerce(Expression(original,start.kind),'int_bool',node)
        result=emitter.coerce(Expression(total,'int'),'int_bool',node)
        return Expression('{'+code+'if '+touched+'{'+result+'}else{'+initial+'}}','int_bool')
    return Expression('{'+code+total+'}','int')


def _emit_float_prod(emitter,node,record,positional,start,wanted):
    """math.prod once a float can take part: an int accumulator until the first float, then doubles."""
    import ast
    from .native_classes import Expression
    from .native_types import EmptyType
    from .native_unions import project,union_kind
    from .native_float_constructor import frame_value
    integer,floating,switched,member=(emitter.fresh()for _ in range(4))
    before,cursor=emitter.capture(emitter.model.iterators.construct(emitter,node,positional[0],kind=record.iterator))
    pulled=emitter.model.iterators.pull(emitter,node,cursor)
    def real(value):
        return emitter.scalar(value).code if value.kind=='float'else frame_value(emitter,value,node)
    def step(kind,code):
        value=Expression('('+code+').clone()',kind)
        if isinstance(kind,EmptyType):return 'match '+code+'{}'
        if kind=='float':
            return ('if '+switched+'{'+floating+'*='+real(value)+';}else{'+floating+'='+real(Expression(integer+'.clone()','int'))+'*'+real(value)+';'
                    +switched+'=true;}')
        product=emitter.numeric.binary(ast.Mult(),emitter.scalar(Expression(integer+'.clone()','int')),emitter.scalar(value),node)
        return 'if '+switched+'{'+floating+'*='+real(value)+';}else{'+integer+'='+emitter.coerce(product,'int',node)+';}'
    action=project(pulled.kind,member,step)if union_kind(pulled.kind)else step(pulled.kind,member)
    if start.kind=='float':
        code=('let mut '+integer+'='+emitter.literal(1)+';let mut '+floating+':f64='+real(start)+';let mut '+switched+'=true;')
    else:
        code=('let mut '+integer+'='+emitter.coerce(start,'int',node)+';let mut '+floating+':f64=0.0;let mut '+switched+'=false;')
    code+=before+'loop{let Some('+member+')=('+pulled.code+')else{break;};'+action+'}'
    from .native_float_identity import wrap
    produced=emitter.coerce(Expression(wrap(emitter,floating,node),'float'),wanted,node)
    if start.kind=='float':result='{let _='+switched+';'+produced+'}'
    else:result='if '+switched+'{'+produced+'}else{'+emitter.coerce(Expression(integer,'int'),wanted,node)+'}'
    return Expression('{'+code+'let _=&'+integer+';'+result+'}',wanted)


class SysAdapter:
    NAMES=frozenset({'exit','setrecursionlimit','getrecursionlimit',
                     'set_int_max_str_digits','get_int_max_str_digits'})

    @staticmethod
    def analyze(model,plan,node,identity,normalized_call,positional,keywords,environment,*,factory):
        from .native_classes import ClassUnsupported,shape
        from .native_integer_digit_limits import NAMES,analyze
        if identity.name in NAMES:
            return analyze(model,plan,node,identity,positional,keywords,factory=factory)
        if identity.name=='exit':
            from .native_exit import analyze,binding_error
            return MemberCall(analyze(model,plan,node,identity,positional,keywords,factory=factory),binding_error(identity,len(positional),keywords))
        count=1 if identity.name=='setrecursionlimit'else 0
        error=None
        if keywords:
            error=f'TypeError: sys.{identity.name}() takes no keyword arguments'
        elif len(positional)!=count:
            required='exactly one argument'if count else'no arguments'
            error=f'TypeError: sys.{identity.name}() takes {required} ({len(positional)} given)'
        if identity.name=='setrecursionlimit'and error is None:
            from .native_types import alternatives
            kind=shape(positional[0])
            if kind is not None and any(choice not in {'int','int_bool','bool'}for choice in alternatives(kind)):
                raise ClassUnsupported(node,'this recursion limit argument needs the Python integer-index protocol',types=(('argument',kind),),proof='canonical recursion limit integer protocol')
        return MemberCall(factory('none'if count else'int'),error)

    @staticmethod
    def emit(emitter,node,identity,record,positional,keywords):
        from .native import _string
        from .native_classes import Expression,shape
        from .native_integer_digit_limits import NAMES,emit
        if identity.name in NAMES:
            return emit(emitter,node,identity,record,positional,keywords)
        kind=shape(record.result)
        if identity.name=='exit':
            from .native_exit import emit
            return emit(emitter,node,identity,positional,keywords,kind)
        if record.error is not None:
            return Expression(emitter.at(f'Err::<{emitter.rust_type(kind)},String>({_string(record.error)}.into())',node),kind)
        if identity.name=='getrecursionlimit':
            return Expression('class_from_usize(class_scope.control.borrow().limit)','int')
        limit=emitter.at(f'class_recursion_limit(&({emitter.number(positional[0])}))',node)
        temporary=emitter.fresh()
        failure=emitter.at(f'Err::<(),String>(format!("RecursionError: cannot set the recursion limit to {{}} at the recursion depth {{}}: the limit is too low",{temporary},class_scope.control.borrow().depth))',node)
        code=f'{{let {temporary}={limit};if {temporary}<=class_scope.control.borrow().depth{{{failure};}}class_scope.control.borrow_mut().limit={temporary};()}}'
        return Expression(code,'none')
