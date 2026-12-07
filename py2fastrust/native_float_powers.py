"""Binary64 power with a finite real/complex native result.

Semantic reference: CPython 3.14 Objects/floatobject.c, float_pow.
This independent implementation uses Rust's native floating operations.
"""
import ast
import math

from .native_types import union_type, alternatives

INTEGRAL=frozenset({'int','bool','int_bool'})
NUMERIC=INTEGRAL|{'float'}
RESULT=union_type('float','complex')


def _real_literals(base,exponent,integer=None):
    from .literal_semantics import Literal,integer_policy
    power=Literal.from_ast(exponent)
    if power is not None and power.kind=='float':
        if not math.isfinite(power.value)or power.value.is_integer():return True
    value=Literal.from_ast(base)
    if value is None:return False
    if value.kind=='float':return not math.isfinite(value.value)or value.value>=0
    if value.kind in{'int','bool'}:
        if integer is None:return 0<=int(value.value)<1<<63
        bits={'i64':64,'i128':128,'bigint':0}[integer]
        return integer_policy(bits).normalize(int(value.value))>=0
    return False


def real_node(node,integer=None,unit=None):
    if isinstance(node,ast.BinOp)and isinstance(node.op,ast.Pow):
        return _real_literals(node.left,node.right,integer)or _nonnegative(node.left,unit)
    if isinstance(node,ast.AugAssign)and isinstance(node.op,ast.Pow):
        return _real_literals(node.target,node.value,integer)
    return False


_WRITERS=frozenset({'globals','vars','locals','exec','eval','setattr','__import__'})


def _bindings(tree):
    """Binding count per name over every scope; a name bound once anywhere has one value."""
    counts={}
    writer=False
    def bind(name,count=1):counts[name]=counts.get(name,0)+count
    for node in ast.walk(tree):
        if isinstance(node,ast.Name):
            if node.id in _WRITERS:writer=True
            if not isinstance(node.ctx,ast.Load):bind(node.id)
        elif isinstance(node,ast.arg):bind(node.arg)
        elif isinstance(node,ast.alias):bind((node.asname or node.name).split('.')[0])
        elif isinstance(node,(ast.Global,ast.Nonlocal)):
            for name in node.names:bind(name,2)
        elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):bind(node.name)
        elif isinstance(node,ast.ExceptHandler)and node.name:bind(node.name)
        elif isinstance(node,(ast.MatchAs,ast.MatchStar))and node.name:bind(node.name)
        elif isinstance(node,ast.MatchMapping)and node.rest:bind(node.rest)
        elif type(node).__name__ in('TypeVar','ParamSpec','TypeVarTuple'):bind(node.name)
    return counts,writer


def _parameter_arguments(tree,counts):
    """(parameter, argument) pairs of functions whose every call is a plain direct call.

    A parameter bound nowhere else holds one of its call arguments (or its
    default). The function must be referenced only as the callee of direct
    calls without expanded arguments: `f(...)` for a module function and
    `x.f(...)` for a method, so no other caller can pass another value.
    """
    if any(isinstance(node,ast.Name)and node.id in('getattr','super','__import__')for node in ast.walk(tree)):return []
    parents={id(child):parent for parent in ast.walk(tree)for child in ast.iter_child_nodes(parent)}
    methods={id(item)for node in ast.walk(tree)if isinstance(node,ast.ClassDef)for item in node.body}
    result=[]
    for function in ast.walk(tree):
        if not isinstance(function,ast.FunctionDef)or function.decorator_list or counts.get(function.name)!=1:continue
        arguments=function.args
        if arguments.posonlyargs or arguments.vararg or arguments.kwarg or arguments.kwonlyargs:continue
        method=id(function)in methods
        names=[argument.arg for argument in arguments.args]
        if method:names=names[1:]
        if not names:continue
        calls=[];valid=True
        for node in ast.walk(tree):
            if isinstance(node,ast.Name)and node.id==function.name and not isinstance(node.ctx,ast.Store):reference=node
            elif isinstance(node,ast.Attribute)and node.attr==function.name:reference=node
            else:continue
            call=parents.get(id(reference))
            if(not isinstance(call,ast.Call)or call.func is not reference or method!=isinstance(reference,ast.Attribute)
                    or any(isinstance(value,ast.Starred)for value in call.args)or any(keyword.arg is None for keyword in call.keywords)):
                valid=False;break
            calls.append(call)
        if not valid or not calls:continue
        defaults=dict(zip(names[len(names)-len(arguments.defaults):],arguments.defaults))if arguments.defaults else{}
        for index,name in enumerate(names):
            values=[]
            for call in calls:
                keyword=next((item.value for item in call.keywords if item.arg==name),None)
                value=call.args[index]if index<len(call.args)else keyword if keyword is not None else defaults.get(name)
                if value is None:values=None;break
                values.append(value)
            if values:result.append((name,_AllOf(tuple(values))))
    return result


class _AllOf:
    """Every value a parameter can receive."""
    def __init__(self,values):self.values=values


def _single_constants(unit):
    """Names bound exactly once in the whole source to a non-negative base.

    With one binding in every scope together, a successful read of the name
    can only see that binding's value. Tuple unpacking of an equally long
    tuple display binds each name to its own element; the element values may
    use other such names."""
    tree=getattr(unit,'tree',None)
    if tree is None:return {}
    cached=getattr(unit,'_native_nonnegative_constants',None)
    if cached is not None:return cached
    counts,writer=_bindings(tree)
    result={}
    if not writer:
        pairs=[]
        for node in ast.walk(tree):
            if not isinstance(node,ast.Assign)or len(node.targets)!=1:continue
            target=node.targets[0]
            if isinstance(target,ast.Name):pairs.append((target.id,node.value))
            elif(isinstance(target,ast.Tuple)and isinstance(node.value,ast.Tuple)and len(target.elts)==len(node.value.elts)
                    and not any(isinstance(item,ast.Starred)for item in target.elts+node.value.elts)):
                pairs.extend((item.id,value)for item,value in zip(target.elts,node.value.elts)if isinstance(item,ast.Name))
        pairs.extend(_parameter_arguments(tree,counts))
        pairs=[(name,value)for name,value in pairs if counts.get(name)==1]
        changed=True
        while changed:
            changed=False
            for name,value in pairs:
                if name in result:continue
                sign=_sign(value,None,result)
                if sign[0]:result[name]=sign;changed=True
    try:unit._native_nonnegative_constants=result
    except AttributeError:pass
    return result


def _nonnegative(node,unit):
    """Whether this base can only be non-negative or NaN, so its powers are real.

    Quotients, and sums or products with a float operand, of non-negative
    literals and of names bound once in the source to such values are never
    negative; a NaN base keeps a real NaN. Integer literals count only below
    2**63, and integer-only sums and products are excluded, because the
    fixed-width integer modes wrap them.
    """
    return _sign(node,unit)[0]


def _sign(node,unit,table=None):
    """(non-negative, float-valued) of a base expression."""
    if isinstance(node,_AllOf):
        signs=[_sign(value,unit,table)for value in node.values]
        return(all(sign[0]for sign in signs),all(sign[1]for sign in signs))
    if isinstance(node,ast.Constant):
        if type(node.value)is float:return(not node.value<0,True)
        if type(node.value)is int:return(0<=node.value<1<<63,False)
        return(False,False)
    if isinstance(node,ast.UnaryOp)and isinstance(node.op,ast.UAdd):return _sign(node.operand,unit,table)
    if isinstance(node,ast.BinOp)and isinstance(node.op,(ast.Add,ast.Mult,ast.Div)):
        left,right=_sign(node.left,unit,table),_sign(node.right,unit,table)
        if not(left[0]and right[0]):return(False,False)
        if isinstance(node.op,ast.Div):return(True,True)
        return(True,True)if left[1]or right[1]else(False,False)
    if isinstance(node,ast.Name)and table is not None:return table.get(node.id,(False,False))
    if isinstance(node,ast.Name)and unit is not None:
        return _single_constants(unit).get(node.id,(False,False))
    return(False,False)


def record_call(model,plan,node,call_arguments):
    """A literal proof belongs to the original explicitly bound invocation."""
    from .call_semantics import normalize_call
    from .native_class_numeric_calls import _bind
    proof=False
    if isinstance(node,ast.Call):
        metadata=normalize_call(node)if call_arguments is None else call_arguments
        if (len(metadata.positional)==len(node.args)and len(metadata.keywords)==len(node.keywords)
                and all(item.expression is source for item,source in zip(metadata.positional,node.args))
                and all(item.name==source.arg and item.expression is source.value
                        for item,source in zip(metadata.keywords,node.keywords))):
            bound,error=_bind(metadata.positional,((item.name,item)for item in metadata.keywords),None)
            if error is None:proof=_real_literals(bound['base'].expression,bound['exp'].expression,model.integer)
    sites=getattr(model,'float_power_real_sites',None)
    if sites is None:sites=model.float_power_real_sites={}
    key=plan.index,id(node)
    sites[key]=sites.get(key,True)and proof


def kind(node,integer=None,*,model=None,plan=None):
    real=real_node(node,integer,getattr(model,'unit',None))
    if model is not None and plan is not None:
        real=real or getattr(model,'float_power_real_sites',{}).get((plan.index,id(node)),False)
    return 'float'if real else RESULT


def retained_real_call(arguments,keywords):
    """pow(base, exp) with a float exponent lowers through `frame`, which keeps float identity."""
    from .native_classes import Expression
    from .native_class_numeric_calls import _bind
    binding,error=_bind(arguments,tuple(keywords.items())if hasattr(keywords,'items')else keywords,Expression('()','none'))
    if error:return False
    base=set(alternatives(binding['base'].kind));exponent=set(alternatives(binding['exp'].kind))
    return bool(base)and base<=NUMERIC and exponent=={'float'}and set(alternatives(binding['mod'].kind))=={'none'}


def requires_frames(unit,analysis):
    from .references import BuiltinIdentity
    nodes={unit.ordinal(node):node for node in ast.walk(unit.tree)}
    for facts in analysis.scopes.values():
        for site,node in nodes.items():
            if isinstance(node,(ast.BinOp,ast.AugAssign))and isinstance(node.op,ast.Pow):
                if real_node(node,None,unit):continue
                base,exponent=(node.left,node.right)if isinstance(node,ast.BinOp)else(node.target,node.value)
                if ('complex'in alternatives(facts.expressions.get(unit.ordinal(base)))
                        or set(alternatives(facts.expressions.get(unit.ordinal(exponent))))&{'float','complex'}):return True
        for call in facts.calls.values():
            if BuiltinIdentity('pow')not in call.identity.alternatives:continue
            exponent=call.positional[1]if len(call.positional)>1 else dict(call.keywords).get('exp')
            if exponent is not None and set(exponent.alternatives)&{'float','complex'}:return True
    return False


def frame(emitter,operator,left,right,node,wanted):
    if not isinstance(operator,ast.Pow)or left.kind not in NUMERIC or right.kind!='float':return None
    from .native_classes import Expression
    from .native_float_constructor import frame_value
    from .native_float_identity import raw,wrap
    emitter.model.float_power_required=True
    first,second,parts=emitter.fresh(),emitter.fresh(),emitter.fresh()
    # Under float identity the operands carry their object identity; the power
    # reads their values and its result is a new float object.
    setup='let '+first+'='+frame_value(emitter,raw(emitter,left),node)+';let '+second+'='+raw(emitter,right).code+';'
    setup+='let '+parts+'='+emitter.at('native_float_power_parts('+first+','+second+')',node)+';'
    result=kind(node,emitter.model.integer,model=emitter.model,plan=emitter.plan)
    real=emitter.coerce(Expression(wrap(emitter,parts+'.0',node),'float'),wanted,node)
    if result=='float':return Expression('{'+setup+real+'}',wanted)
    emitter.model.complex_values_required=True
    complex_value='NativeComplex{real:'+parts+'.0,imag:'+parts+'.1}'
    other=emitter.coerce(Expression(complex_value,'complex'),wanted,node)
    return Expression('{'+setup+'if '+parts+'.2{'+other+'}else{'+real+'}'+'}',wanted)


RUNTIME=r'''
fn native_float_power_parts(base:f64,exponent:f64)->Result<(f64,f64,bool),String>{
    let real=|value|(value,0.0_f64,false);
    if exponent==0.0{return Ok(real(1.0));}
    if base.is_nan(){return Ok(real(base));}
    if exponent.is_nan(){return Ok(real(if base==1.0{1.0}else{exponent}));}
    let magnitude=base.abs();
    if exponent.is_infinite(){
        return Ok(real(if magnitude==1.0{1.0}else if(exponent>0.0)==(magnitude>1.0){f64::INFINITY}else{0.0}));
    }
    let odd=exponent.abs()%2.0==1.0;
    if base.is_infinite(){
        return Ok(real(if exponent>0.0{if odd{base}else{magnitude}}else if odd{0.0_f64.copysign(base)}else{0.0}));
    }
    if base==0.0{
        if exponent<0.0{return Err("ZeroDivisionError: zero to a negative power".to_owned());}
        return Ok(real(if odd{base}else{0.0}));
    }
    let complex=base<0.0&&exponent.fract()!=0.0;
    let value=if magnitude==1.0{1.0}else{magnitude.powf(exponent)};
    if value.is_infinite(){
        return Err(if complex{"OverflowError: complex exponentiation"}else{"OverflowError: (34, 'Numerical result out of range')"}.to_owned());
    }
    if value.is_nan(){return Err("ValueError: invalid floating exponentiation".to_owned());}
    if complex{
        let phase=std::f64::consts::PI*exponent;
        return Ok((value*phase.cos(),value*phase.sin(),true));
    }
    Ok(real(if base<0.0&&odd{-value}else{value}))
}
'''
