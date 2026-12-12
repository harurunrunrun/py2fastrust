"""Canonical module functions use one native CPython-compatible MT stream."""
import ast
from dataclasses import dataclass
from types import SimpleNamespace

from .call_semantics import FunctionSignature,CallBindingError
from .native_types import EMPTY,ListType,alternatives


SIGNATURES={
 'Random':FunctionSignature.declaration(('self','x'),default_names=('x',)),
 'choice':FunctionSignature.declaration(('self','seq')),
 'seed':FunctionSignature.declaration(('self','a','version'),default_names=('a','version')),
 'randrange':FunctionSignature.declaration(('self','start','stop','step'),default_names=('stop','step')),
 'randint':FunctionSignature.declaration(('self','a','b')),
 'shuffle':FunctionSignature.declaration(('self','x')),
 'sample':FunctionSignature.declaration(('self','population','k'),keyword_only=('counts',),default_names=('counts',)),
 'uniform':FunctionSignature.declaration(('self','a','b')),
 'expovariate':FunctionSignature.declaration(('self','lambd'),default_names=('lambd',)),
 'triangular':FunctionSignature.declaration(('self','low','high','mode'),default_names=('low','high','mode')),
 'randbytes':FunctionSignature.declaration(('self','n')),
 'getstate':FunctionSignature.declaration(('self',)),
 'setstate':FunctionSignature.declaration(('self','state')),
 'gauss':FunctionSignature.declaration(('self','mu','sigma'),default_names=('mu','sigma')),
 'choices':FunctionSignature.declaration(('self','population','weights'),keyword_only=('cum_weights','k'),default_names=('weights','cum_weights','k')),
}
NUMBERS=frozenset({'int','bool','int_bool','float'})
C_FUNCTIONS=frozenset({'random','getrandbits'})
PRIMITIVE=frozenset({'int','bool','int_bool','float','none','str','bytes'})
NONSEQUENCE_POPULATIONS=frozenset({'int','bool','int_bool','float','complex','none','dict','set','iterator','function'})


@dataclass(frozen=True)
class RandomType:
    """A random.Random instance: a handle to its own MT state."""
    _native_random=True
    _native_stored_reference=True
    _native_reference_cloneable=True
    _native_owned_kinds=()
    _native_python_type_name='Random'
    _native_kind_tag='random_instance'
    rust='ClassRandomStream'


RANDOM=RandomType()
METHODS=frozenset({'seed','random','getrandbits','randrange','randint','shuffle','choice','sample','uniform','gauss','choices','expovariate','triangular','randbytes','getstate','setstate'})
GLOBAL_STREAM='&class_random_global()'


@dataclass
class RandomCall:
    result:object
    error:str|None=None


def binding(name,positional,keywords,metadata):
    if name in C_FUNCTIONS:
        if keywords:return 'TypeError: Random.'+name+'() takes no keyword arguments'
        count=len(positional)
        if name=='random'and count:return 'TypeError: Random.random() takes no arguments ('+str(count)+' given)'
        if name=='getrandbits'and count!=1:return 'TypeError: Random.getrandbits() takes exactly one argument ('+str(count)+' given)'
        return None
    pairs=tuple(keywords.items())if isinstance(keywords,dict)else keywords
    try:SIGNATURES[name].bind([None]+positional,pairs,{'a':None,'x':None,'version':None,'stop':None,'step':None,'counts':None,
                                                          'mu':None,'sigma':None,'lambd':None,'weights':None,'cum_weights':None,'k':None,
                                                          'low':None,'high':None,'mode':None,'n':None,'state':None})
    except CallBindingError as error:
        from .native_aot_callables import binding_error
        target=SimpleNamespace(signature=SIGNATURES[name],qualified_name='Random.'+name,node=metadata)
        return binding_error(target,metadata,error,implicit_count=1)
    return None


def arguments(name,positional,keywords,*,emitter=None):
    if name in C_FUNCTIONS:return positional
    if emitter is None:
        from .native_classes import Cell
        none=Cell('none');integer=Cell('int');real=lambda value:Cell('float')
    else:
        from .native_classes import Expression
        none=Expression('()','none');integer=Expression(emitter.literal(1),'int')
        from .native_float_identity import literal
        real=lambda value:Expression(literal(emitter,repr(value)+'_f64',value,None),'float')
    defaults={'a':none,'x':none,'version':integer if emitter is None else Expression(emitter.literal(2),'int'),'stop':none,'step':integer,'counts':none,
              'mu':real(0.0),'sigma':real(1.0),'lambd':real(1.0),'weights':none,'cum_weights':none,'k':integer,
              'low':real(0.0),'high':real(1.0),'mode':none}
    pairs=tuple(keywords.items())if isinstance(keywords,dict)else keywords
    return SIGNATURES[name].bind([none]+positional,pairs,defaults).by_name


def supported_index(model,node,value,label):
    from .native_classes import shape,ClassUnsupported,domain
    from .native_types import EmptyType
    sealed={'int','bool','int_bool','float','none','str','bytes','list','tuple','tuple_sequence','dict','set','deque','iterator','function','array','builtin_singleton','exception_class','exception_value'}
    for kind in alternatives(shape(value)):
        if kind is None or isinstance(kind,EmptyType)or domain(kind)in sealed:continue
        raise ClassUnsupported(node,'random '+label+' requires this value\'s __index__ conversion or an unimplemented native type-error adapter; builtin integral arguments and sealed primitive errors are implemented',types=((label,kind),),proof='native random '+label+' index protocol')


class RandomAdapter:
    NAMES=frozenset({'seed','random','getrandbits','randrange','randint','shuffle','choice','sample','uniform','gauss','choices','expovariate','triangular','randbytes','getstate','setstate','Random'})
    TYPES=frozenset({'Random'})

    @staticmethod
    def match_type(emitter,node,value,name):
        from .native_unions import project,union_kind
        from .native_classes import Expression
        if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:RandomAdapter.match_type(emitter,node,Expression(code,kind),name))
        return str(isinstance(value.kind,RandomType)).lower()
    DISPLAY_REQUIRES_BOUND_RECEIVER=True

    @staticmethod
    def member_type_name(name):return 'builtin_function_or_method'if name in C_FUNCTIONS else'method'

    @staticmethod
    def analyze(model,plan,node,identity,metadata,positional,keywords,environment,*,factory):
        from .native_classes import shape,ClassUnsupported
        from .native_arrays import array_kind
        name=identity.name;failure=binding(name,positional,keywords,metadata)
        if failure:return RandomCall(factory(EMPTY),failure)
        return analyze_values(model,node,name,arguments(name,positional,keywords),factory,plan=plan)

    @staticmethod
    def emit(emitter,node,identity,record,positional,keywords):
        # A recorded binding error is raised without binding the arguments.
        values=None if record.error else arguments(identity.name,positional,keywords,emitter=emitter)
        return emit_values(emitter,node,identity.name,record,values,GLOBAL_STREAM)


def result_list(model,plan,node,population,element,factory):
    """A fresh list allocation at this call whose items come from the population."""
    if plan is None:return factory(ListType(element))
    from .native_classes import Cell,tuple_cell
    from .native_union_sequences import branches
    item=Cell()
    items=[]
    for root in branches(population):
        if root.tag in {'list','tuple_sequence'}:items.extend(root.args)
        elif tuple_cell(root):items.extend(root.args)
        elif root.tag=='range':items.append(Cell('int'))
    for source in items or [model.cell_for_kind(element)]:model.contribute(item,source,node)
    return model.cell(plan,node,'list',(item,))


def analyze_values(model,node,name,values,factory,*,plan=None):
        from .native_classes import shape,ClassUnsupported
        from .native_arrays import array_kind
        model.native_random_required=True
        if name=='Random':
            for kind in alternatives(shape(values['x'])):
                if kind is None or kind in {'none','int','bool','int_bool','str','bytes','float'}:continue
                raise ClassUnsupported(node,'random.Random() with a '+str(kind)+' seed needs its seed conversion; integer, None, str, bytes and float seeds are implemented',types=(('seed',kind),),proof='native random seed conversion')
            return RandomCall(factory(RANDOM))
        if name=='choice':
            sequence=shape(values['seq'])
            if not model.final and(sequence is None or None in alternatives(sequence)):return RandomCall(factory(EMPTY))
            element=choice_element(sequence)
            if element is None:
                raise ClassUnsupported(node,'random.choice() needs indexed access for this sequence; native lists, tuples and ranges are implemented',types=(('sequence',sequence),),proof='native random choice sequence')
            return RandomCall(factory(element))
        if name=='seed':
            from .native_classes import domain

            versions = alternatives(shape(values['version']))
            for kind in alternatives(shape(values['a'])):
                if kind is None or kind in {'none','int','bool','int_bool'}:continue
                if kind in {'str','bytes','float'}:
                    if kind!='float'and any(version not in {'int','bool'}for version in versions if version is not None):
                        raise ClassUnsupported(node,'random.seed() of text with a non-integer version needs that version\'s equality protocol',proof='random seed version comparison effects')
                    continue
                # Invalid sealed/container seeds produce Python's ordinary type error.
                if domain(kind)=='object':raise ClassUnsupported(node,'random.seed() with a source instance needs its Python seed-type validation and possible custom version comparison; this seed object protocol is not implemented',proof='native random seed object validation')
            # These builtin containers cannot compare equal to 1 or 2 and do
            # not consult their elements when the other operand is an int.
            containers = {'array', 'bytearray', 'deque', 'dict', 'list', 'range', 'set', 'tuple', 'tuple_sequence'}
            if any(kind is not None and kind not in PRIMITIVE and domain(kind) not in containers for kind in versions):
                raise ClassUnsupported(node,'random.seed(version=...) needs the version equality protocol for this type',proof='random seed version comparison effects')
        elif name in {'uniform','gauss','expovariate'}:
            for label in(('a','b')if name=='uniform'else('lambd',)if name=='expovariate'else('mu','sigma')):
                for kind in alternatives(shape(values[label])):
                    if kind is None or kind in NUMBERS:continue
                    raise ClassUnsupported(node,'Random.'+name+'() with a '+str(kind)+' argument needs its numeric protocol; int and float arguments are implemented',types=((label,kind),),proof='native random real arguments')
        elif name=='randbytes':
            supported_index(model,node,values['n'],'byte count')
            return RandomCall(factory('bytes'))
        elif name in {'getstate','setstate'}:
            from .native_classes import Cell
            from .native_types import TupleType,TupleSequenceType
            if plan is None:raise ClassUnsupported(node,'Random.'+name+'() needs its call plan for the state tuple',proof='native random state tuple')
            if name=='getstate':
                gauss=Cell();model.contribute(gauss,Cell('none'),node);model.contribute(gauss,Cell('float'),node)
                result=model.cell(plan,node,identity=('random_state',))
                model.contribute(result,Cell('tuple',(Cell('int'),Cell('tuple_sequence',(Cell('int'),)),gauss)),node)
                return RandomCall(result)
            state=shape(values['state'])
            if state is None and not model.final:return RandomCall(factory('none'))
            ok=(isinstance(state,TupleType)and len(state.fields)==3 and state.fields[0]in {'int','bool'}
                and type(state.fields[1])is TupleSequenceType and state.fields[1].element in {'int','bool'}
                and all(kind in {'none','float'}for kind in alternatives(state.fields[2])))
            if not ok:
                raise ClassUnsupported(node,'Random.setstate() is implemented for (version, tuple of ints, None or float) states such as getstate() returns; other state values need their unpacking/conversion protocols',types=(('state',state),),proof='native random state tuple')
            return RandomCall(factory('none'))
        elif name=='triangular':
            from .native_classes import Cell
            for label in('low','high','mode'):
                for kind in alternatives(shape(values[label])):
                    if kind is None or kind in NUMBERS or label=='mode'and kind=='none':continue
                    raise ClassUnsupported(node,'Random.triangular() with a '+str(kind)+' argument needs its numeric protocol; int and float arguments are implemented',types=((label,kind),),proof='native random real arguments')
            result=model.cell(plan,node,identity=('random_triangular',))
            model.contribute(result,Cell('float'),node)
            # A zero high - low with a mode returns low itself (ZeroDivisionError path).
            if any(kind!='none'for kind in alternatives(shape(values['mode']))):model.contribute(result,values['low'],node)
            return RandomCall(result)
        elif name=='choices':
            from .native_types import TupleSequenceType
            supported_index(model,node,values['k'],'sample size')
            population=shape(values['population'])
            if not model.final and(population is None or None in alternatives(population)):return RandomCall(factory(EMPTY))
            elements=[]
            from .native_types import TupleType
            from .native_classes import domain
            for kind in alternatives(population):
                if isinstance(kind,(ListType,TupleSequenceType)):elements.append(EMPTY if kind.element is None else kind.element)
                elif isinstance(kind,TupleType):elements.extend(kind.fields)
                elif domain(kind)=='range':elements.append('int')
                else:
                    raise ClassUnsupported(node,'random.choices() needs indexed access for this population; native lists and tuples are implemented',types=(('population',kind),),proof='native random choices population')
            given=[]
            for label in('weights','cum_weights'):
                kinds=alternatives(shape(values[label]))
                if all(kind=='none'for kind in kinds):continue
                for kind in kinds:
                    if kind is None:continue
                    if not isinstance(kind,(ListType,TupleSequenceType))or not all(part is None or part in NUMBERS for part in alternatives(kind.element)):
                        raise ClassUnsupported(node,'random.choices() weights need a native list or tuple of numbers',types=((label,kind),),proof='native random choices weights')
                given.append(label)
            from .native_types import union_type
            result=result_list(model,plan,node,values['population'],union_type(*elements),factory)
            if len(given)==2:return RandomCall(result,'TypeError: Cannot specify both weights and cumulative weights')
            return RandomCall(result)
        elif name=='getrandbits':supported_index(model,node,values[0],'bit count')
        elif name=='randrange':
            supported_index(model,node,values['start'],'start')
            supported_index(model,node,values['stop'],'stop')
            supported_index(model,node,values['step'],'step')
        elif name=='randint':
            supported_index(model,node,values['a'],'lower bound')
            supported_index(model,node,values['b'],'upper bound')
        elif name=='sample':
            from .native_classes import domain
            from .native_types import EmptyType,TupleType,TupleSequenceType
            from .native_random_counts import analyze as count_analysis
            count_analysis(model,node,values['counts'])
            supported_index(model,node,values['k'],'sample size')
            population=shape(values['population'])
            if not model.final and(population is None or None in alternatives(population)):return RandomCall(factory(EMPTY))
            elements=[]
            for kind in alternatives(population):
                if domain(kind)=='range':elements.append('int')
                elif isinstance(kind,(ListType,TupleSequenceType)):elements.append(EMPTY if kind.element is None else kind.element)
                elif isinstance(kind,TupleType):elements.extend(kind.fields or (EMPTY,))
                elif isinstance(kind,EmptyType)or domain(kind)in NONSEQUENCE_POPULATIONS:elements.append(EMPTY)
                else:
                    raise ClassUnsupported(node,'random.sample() needs indexed access for this population; native ranges, lists and tuples are implemented',types=(('population',kind),),proof='native random sample population')
            from .native_types import union_type
            return RandomCall(result_list(model,plan,node,values['population'],union_type(*elements),factory))
        elif name=='shuffle':
            kind=shape(values['x'])
            from .native_types import TupleType,TupleSequenceType
            def shufflable(part):
                return isinstance(part,(ListType,TupleType,TupleSequenceType))or part in {'str','bytes'}or array_kind(part)
            if kind is not None and not all(shufflable(part)for part in alternatives(kind)or(kind,)):
                raise ClassUnsupported(node,'random.shuffle() needs ordered mutable item access for this receiver; native standard lists and numeric arrays are implemented, but user/immutable sequence shuffle protocols are not',types=(('sequence',kind),),proof='native random mutable shuffle sequence')
        return RandomCall(factory('float'if name in {'random','uniform','gauss','expovariate'}else'int'if name in {'getrandbits','randrange','randint'}else'none'))


def choice_element(kind):
    """The element kind random.choice() returns from this sequence, if indexed."""
    from .native_classes import domain
    from .native_types import TupleType,TupleSequenceType,union_type
    parts=alternatives(kind)
    if not parts:return None
    elements=[]
    for part in parts:
        if isinstance(part,(ListType,TupleSequenceType)):
            # An empty list has no element kind; choosing from it raises.
            elements.append(EMPTY if part.element is None else part.element)
        elif isinstance(part,TupleType)and part.fields:elements.append(union_type(*part.fields))
        elif domain(part)=='range':elements.append('int')
        # seq[randbelow(len(seq))]: a character of a str, an int of bytes.
        elif part=='str':elements.append('str')
        elif part=='bytes':elements.append('int')
        # Values without len() raise TypeError at run time.
        elif part in {'none','int','bool','int_bool','float'}:continue
        else:return None
    return union_type(*elements)if elements else None


def emit_values(emitter,node,name,record,values,stream):
        from .native_classes import Expression,shape
        from .native import _string
        from .native_unions import union_kind,project
        wanted=shape(record.result)
        if record.error:return Expression(emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+_string(record.error)+'.to_owned())',node),wanted)
        if name=='Random':
            seed=values['x']
            def created(kind,code):
                value=Expression(code,kind)
                if kind in {'str','bytes','float'}:
                    return 'Rc::new(RefCell::new(Some('+seed_state(emitter,node,value,Expression(emitter.literal(2),'int'))+')))'
                state='ClassRandomMt::entropy()'if kind=='none'else'ClassRandomMt::integer(&class_random_from_native(&('+emitter.number(value)+')))'
                return 'Rc::new(RefCell::new(Some('+state+')))'
            code=project(seed.kind,seed.code,created)if union_kind(seed.kind)else created(seed.kind,seed.code)
            return Expression(code,RANDOM)
        if name=='choice':return choice_value(emitter,node,values['seq'],wanted,stream)
        if name=='seed':
            seed=values['a']
            def seeded(kind,code):
                value=Expression(code,kind)
                if kind=='none':return emitter.at('class_random_seed_none('+stream+')',node)
                if kind in {'str','bytes','float'}:
                    state=seed_state(emitter,node,value,values['version'])
                    return '{let state='+state+';*('+stream+').borrow_mut()=Some(state);}'
                if kind in {'int','bool','int_bool'}:return emitter.at('class_random_seed_integer('+stream+',&('+emitter.number(value)+'))',node)
                return emitter.at('Err::<(),String>("TypeError: The only supported seed types are:\\nNone, int, float, str, bytes, and bytearray.".to_owned())',node)
            code=project(seed.kind,seed.code,seeded)if union_kind(seed.kind)else seeded(seed.kind,seed.code)
        elif name=='random':
            # Each call makes a new float object, retained as one under float identity.
            from .native_float_identity import wrap
            code=wrap(emitter,emitter.at('class_random_float('+stream+')',node),node)
        elif name in {'uniform','gauss'}:
            from .native_float_identity import wrap
            first,second=(values['a'],values['b'])if name=='uniform'else(values['mu'],values['sigma'])
            left,right=emitter.fresh(),emitter.fresh()
            setup='let '+left+'='+real_value(emitter,node,first)+';let '+right+'='+real_value(emitter,node,second)+';'
            code=wrap(emitter,'{'+setup+emitter.at('class_random_'+name+'('+stream+','+left+','+right+')',node)+'}',node)
        elif name=='expovariate':
            from .native_float_identity import wrap
            rate=emitter.fresh()
            setup='let '+rate+'='+real_value(emitter,node,values['lambd'])+';'
            code=wrap(emitter,'{'+setup+emitter.at('class_random_expovariate('+stream+','+rate+')',node)+'}',node)
        elif name=='triangular':code=triangular_value(emitter,node,values,wanted,stream)
        elif name=='randbytes':code=emitter.at('class_random_bytes('+stream+',&('+index_value(emitter,node,values['n'])+'))',node)
        elif name=='getstate':code=getstate_value(emitter,node,wanted,stream)
        elif name=='setstate':code=setstate_value(emitter,node,values['state'],stream)
        elif name=='choices':code=choices_value(emitter,node,values,wanted,stream)
        elif name=='getrandbits':code=emitter.at('class_random_bits('+stream+',&('+index_value(emitter,node,values[0])+'))',node)
        elif name=='randrange':code=range_value(emitter,node,values,stream)
        elif name=='randint':code=randint_value(emitter,node,values,stream)
        elif name=='sample':code=sample_value(emitter,node,values,wanted,stream)
        else:code=shuffle_value(emitter,node,values['x'],stream)
        return Expression(code,wanted)


def seed_state(emitter,node,value,version):
    """An MT state seeded like Random.seed for str, bytes and float values."""
    if value.kind=='float':
        return emitter.at('class_random_mt_float('+emitter.scalar(value).code+')',node)
    if value.kind=='str':
        points='('+value.code+').as_str().chars().map(|c|c as u32).collect::<Vec<u32>>()'
        data='('+value.code+').as_str().as_bytes()'
    else:
        points='('+value.code+').iter().map(|b|*b as u32).collect::<Vec<u32>>()'
        data='&('+value.code+')[..]'
    return emitter.at('class_random_mt_text(&'+points+','+data+',&('+emitter.number(version)+'))',node)


def getstate_value(emitter,node,wanted,stream):
    """(3, the 624 MT words plus the index, gauss_next) as Random.getstate returns."""
    from .native_classes import Expression
    from .native_types import TupleType
    words,gauss=emitter.fresh(),emitter.fresh()
    emitter.model.materialized_tuple=True
    gauss_kind=wanted.fields[2]
    none=emitter.coerce(Expression('()','none'),gauss_kind,node)
    value=emitter.coerce(Expression('value','float'),gauss_kind,node)
    to_native='class_random_to_native(Int::from_i128(word as i128))'
    return ('{let ('+words+','+gauss+')='+emitter.at('class_random_state('+stream+')',node)+';'
            '('+emitter.literal(3)+',NativeTuple::from_vec('+words+'.into_iter().map(|word|'+to_native+').collect()),'
            'match '+gauss+'{None=>'+none+',Some(value)=>'+value+'})}')


def setstate_value(emitter,node,state,stream):
    from .native_classes import Expression
    held,words=emitter.fresh(),emitter.fresh()
    gauss_kind=state.kind.fields[2]
    from .native_unions import project,union_kind
    def gauss(kind,code):
        return 'None'if kind=='none'else'Some('+emitter.scalar(Expression('('+code+').clone()','float')).code+')'
    gauss_code=project(gauss_kind,held+'.2',gauss)if union_kind(gauss_kind)else gauss(gauss_kind,held+'.2')
    version=emitter.number(Expression(held+'.0.clone()',state.kind.fields[0]))
    items='('+held+'.1).as_slice().iter().map(|item|class_random_from_native(&('+emitter.number(Expression('item.clone()',state.kind.fields[1].element))+'))).collect::<Vec<Int>>()'
    return ('{let '+held+'=('+state.code+').clone();let '+words+'='+items+';'
            +emitter.at('class_random_setstate('+stream+',&('+version+'),'+words+','+gauss_code+')',node)+'}')


def triangular_value(emitter,node,values,wanted,stream):
    """Lib/random.py triangular: u=random(); c from mode; mirror when u > c."""
    import ast
    from .native_classes import Expression
    from .native_unions import project,union_kind
    from .native_float_identity import wrap
    numeric=emitter.numeric
    names=[emitter.fresh()for _ in range(3)]
    setup=''
    held=[]
    for name,label in zip(names,('low','high','mode')):
        value=values[label]
        setup+='let '+name+'='+value.code+';'
        held.append(Expression(name+'.clone()',value.kind))
    low,high,mode=held
    u,c,root=emitter.fresh(),emitter.fresh(),emitter.fresh()
    setup+='let '+u+':f64='+emitter.at('class_random_float('+stream+')',node)+';'
    def finish(low,high):
        # low + (high - low) * sqrt(u * c), with mirrored bounds when u > c.
        span=numeric.binary(ast.Sub(),emitter.scalar(high),emitter.scalar(low),node)
        scaled=numeric.binary(ast.Mult(),span,Expression(root,'float'),node)
        total=numeric.binary(ast.Add(),emitter.scalar(low),scaled,node)
        return emitter.coerce(Expression(wrap(emitter,total.code,node),'float'),wanted,node)
    def with_mode(kind,code):
        if kind=='none':
            body='let '+c+':f64=0.5;'
            return '{'+body+tail()+'}'
        current=Expression('('+code+').clone()',kind)
        numerator=numeric.binary(ast.Sub(),emitter.scalar(current),emitter.scalar(low),node)
        denominator=numeric.binary(ast.Sub(),emitter.scalar(high),emitter.scalar(low),node)
        den=emitter.fresh()
        zero=emitter.comparison(ast.Eq(),Expression(den+'.clone()',denominator.kind),Expression(emitter.literal(0),'int',0),node)
        # int / int is Python true division of the exact difference.
        quotient=numeric.binary(ast.Div(),numerator,Expression(den+'.clone()',denominator.kind),node)
        return ('{let '+den+'='+denominator.code+';if '+zero+'{'+emitter.coerce(low,wanted,node)+'}else{let '+c+':f64='+quotient.code+';'+tail()+'}}')
    def tail():
        return ('let '+root+':f64;if '+u+'>'+c+'{'+root+'=((1.0-'+u+')*(1.0-'+c+')).sqrt();'+finish(high,low)+'}'
                'else{'+root+'=('+u+'*'+c+').sqrt();'+finish(low,high)+'}')
    body=project(mode.kind,mode.code,with_mode)if union_kind(mode.kind)else with_mode(mode.kind,mode.code)
    return '{'+setup+body+'}'


def choice_value(emitter,node,sequence,wanted,stream):
    from .native_classes import Expression,domain
    from .native_types import TupleType,TupleSequenceType
    from .native_unions import union_kind,project
    def chosen(kind,code):
        index=emitter.fresh()
        if isinstance(kind,ListType):
            items=emitter.fresh()
            value=Expression('{let '+items+'=('+code+').borrow();let '+index+'='+emitter.at('class_random_index('+stream+','+items+'.len())',node)+';'+items+'['+index+'].clone()}',kind.element)
        elif isinstance(kind,TupleSequenceType):
            value=Expression('{let '+index+'='+emitter.at('class_random_index('+stream+',('+code+').len())',node)+';('+code+').as_slice()['+index+'].clone()}',kind.element)
        elif kind=='str':
            text=emitter.fresh()
            if emitter.model.string_mode=='ascii':
                item=f'NativeText::from({text}.as_bytes()[{index}] as char)'
                length=f'{text}.len()'
            else:
                item=f'NativeText::from({text}.chars().nth({index}).expect("validated text index").to_string())'
                length=f'{text}.codepoint_len()'
            draw=emitter.at(f'class_random_index({stream},{length})',node)
            value=Expression(f'{{let {text}=&({code});let {index}={draw};{item}}}','str')
        elif kind=='bytes':
            data=emitter.fresh()
            draw=emitter.at(f'class_random_index({stream},{data}.len())',node)
            value=Expression(f'{{let {data}=&({code});let {index}={draw};class_from_usize({data}[{index}] as usize)}}','int')
        elif domain(kind)=='range':
            items=emitter.fresh()
            draw=emitter.at(f'class_random_range_len({items}).and_then(|length|class_random_index({stream},length))',node)
            item=_range_item(emitter,items,index)
            value=Expression(f'{{let {items}=&({code});let {index}={draw};{item}}}','int')
        elif not isinstance(kind,TupleType):
            from .native_class_builtins import _type_name
            message='format!("TypeError: object of type \'{}\' has no len()",'+_type_name(emitter,Expression(code,kind),node)+')'
            return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+message+')',node)
        else:
            from .native_types import union_type
            element=union_type(*kind.fields);owner=emitter.fresh()
            item=fixed_tuple_item(emitter,node,kind,owner,index,element)
            value=Expression('{let '+owner+'=&('+code+');let '+index+'='+emitter.at('class_random_index('+stream+','+str(len(kind.fields))+')',node)+';'+item+'}',element)
        return emitter.coerce(value,wanted,node)
    code=project(sequence.kind,sequence.code,chosen)if union_kind(sequence.kind)else chosen(sequence.kind,sequence.code)
    return Expression(code,wanted)


def fixed_tuple_item(emitter,node,kind,owner,index,wanted):
    from .native_classes import Expression
    arms=[]
    for position,field in enumerate(kind.fields):
        value=Expression(f'{owner}.{position}.clone()',field)
        arms.append(f'{position}=>{emitter.coerce(value,wanted,node)},')
    return f'match {index}{{'+''.join(arms)+'_=>unreachable!()}'


def analyze_method(model,plan,node,owner,positional,keywords,environment):
    """A method call on a random.Random instance uses that instance's state."""
    from .native_classes import shape,ClassUnsupported,Cell
    kinds=alternatives(shape(owner))
    if not kinds or not any(isinstance(kind,RandomType)for kind in kinds):return None
    if not all(isinstance(kind,RandomType)for kind in kinds):
        raise ClassUnsupported(node,'a method call on a random.Random instance or another value needs per-branch dispatch; that call layout is not implemented',proof='finite random instance receiver')
    name=node.func.attr
    if name not in METHODS:raise ClassUnsupported(node,'Random.'+name+'() is not implemented by the native MT adapter',proof='native random method '+name)
    if any(isinstance(value,ast.Starred)for value in node.args)or any(key is None for key,_ in keywords):
        raise ClassUnsupported(node,'Random.'+name+'() with expanded arguments is not implemented',proof='expanded random method arguments')
    keywords=dict(keywords)
    factory=lambda kind:model.cell_for_kind(kind)
    from .call_semantics import normalize_call
    failure=binding(name,list(positional),keywords,normalize_call(node))
    record=RandomCall(factory(EMPTY),failure)if failure else analyze_values(model,node,name,arguments(name,list(positional),keywords),factory,plan=plan)
    if not hasattr(model,'native_random_methods'):model.native_random_methods={}
    model.native_random_methods[plan.index,id(node)]=record
    return model.remember(plan,node,record.result)


def emit_method(emitter,node):
    from .call_semantics import normalize_call
    record=getattr(emitter.model,'native_random_methods',{}).get((emitter.plan.index,id(node)))
    if record is None:return None
    setup,owner=emitter.capture(emitter.expression(node.func.value))
    positional,keywords=[],{}
    for argument in normalize_call(node).evaluation_order:
        before,value=emitter.capture(emitter.expression(argument.expression));setup+=before
        if argument.name is None:positional.append(value)
        else:keywords[argument.name]=value
    from .native_classes import Expression
    values=None if record.error else arguments(node.func.attr,positional,keywords,emitter=emitter)
    result=emit_values(emitter,node,node.func.attr,record,values,'&'+owner.code)
    # Bind the result so no borrow temporary outlives the captured operands.
    value=emitter.fresh()
    return Expression('{'+setup+'let '+value+'='+result.code+';'+value+'}',result.kind)


def _i128(emitter,count):
    """A count as i128; arbitrary-precision counts saturate (they only meet range checks)."""
    if emitter.model.integer!='bigint':return '('+count+') as i128'
    return '('+count+').to_i128().unwrap_or(if ('+count+').is_negative(){i128::MIN}else{i128::MAX})'


def _range_item(emitter,source,index='index'):
    """The range item at a usize `index`."""
    if emitter.model.integer=='bigint':
        return source+'.start.exact_add(&'+source+'.step.exact_mul(&Int::from_i128('+index+' as i128)))'
    return source+'.start.wrapping_add(('+source+'.step).wrapping_mul('+index+' as NativeInt))'


def index_value(emitter,node,value):
    from .native_classes import Expression,ClassUnsupported
    from .native_types import EmptyType
    from .native_unions import union_kind,project
    from .native_class_builtins import _type_name
    if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:index_value(emitter,node,Expression(code,kind)))
    if isinstance(value.kind,EmptyType):return 'native_empty::<NativeInt>('+value.code+')'
    if value.kind in {'int','bool','int_bool'}:return emitter.number(value)
    return emitter.at('Err::<NativeInt,String>(format!("TypeError: \'{}\' object cannot be interpreted as an integer",'+_type_name(emitter,value,node)+'))',node)


def exact(emitter,code):
    return '('+code+').clone()'if emitter.model.integer=='bigint'else'Int::exact_small(('+code+')as i128)'


def is_one(emitter,value):
    from .native_classes import Expression
    from .native_unions import project,union_kind
    if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:is_one(emitter,Expression(code,kind)))
    if value.kind=='int':return '('+value.code+').to_i128()==Some(1)'if emitter.model.integer=='bigint'else'('+value.code+').clone()==1'
    if value.kind=='int_bool':
        check='value.to_i128()==Some(1)'if emitter.model.integer=='bigint'else'*value==1'
        return 'matches!(&('+value.code+'),NativeScalar::Int(value)if '+check+')'
    return 'false'


def range_value(emitter,node,values,stream):
    from .native_classes import Expression
    from .native_unions import project,union_kind
    start=values['start'];stop=values['stop'];step=values['step']
    first=emitter.fresh();setup='let '+first+'='+exact(emitter,index_value(emitter,node,Expression('('+start.code+').clone()',start.kind)))+';'
    def stopped(kind,code):
        if kind=='none':
            bad=emitter.at('Err::<(),String>("TypeError: Missing a non-None stop argument".to_owned())',node)
            return '{if !('+is_one(emitter,step)+'){'+bad+';}'+emitter.at('class_random_range_one('+stream+',&'+first+')',node)+'}'
        stop_value=Expression(code,kind);last,stride=emitter.fresh(),emitter.fresh()
        prefix='let '+last+'='+exact(emitter,index_value(emitter,node,stop_value))+';let '+stride+'='+exact(emitter,index_value(emitter,node,Expression('('+step.code+').clone()',step.kind)))+';'
        start_text=emitter.show(start,node);stop_text=emitter.show(stop_value,node);step_text=emitter.show(step,node)
        message='|include_step|if include_step{format!("ValueError: empty range in randrange({}, {}, {})",'+start_text+','+stop_text+','+step_text+')}else{format!("ValueError: empty range in randrange({}, {})",'+start_text+','+stop_text+')}'
        return '{'+prefix+emitter.at('class_random_range_step('+stream+',&'+first+',&'+last+',&'+stride+','+message+')',node)+'}'
    body=project(stop.kind,stop.code,stopped)if union_kind(stop.kind)else stopped(stop.kind,stop.code)
    return '{'+setup+body+'}'


def randint_value(emitter,node,values,stream):
    from .native_classes import Expression
    lower,upper=values['a'],values['b']
    first,last=emitter.fresh(),emitter.fresh()
    setup='let '+first+'='+exact(emitter,index_value(emitter,node,Expression('('+lower.code+').clone()',lower.kind)))+';'
    setup+='let '+last+'='+exact(emitter,index_value(emitter,node,Expression('('+upper.code+').clone()',upper.kind)))+';'
    return '{'+setup+emitter.at('class_random_randint('+stream+',&'+first+',&'+last+')',node)+'}'


def shuffle_value(emitter,node,value,stream):
    from .native_classes import Expression,ClassUnsupported
    from .native_arrays import ArrayType
    from .native_unions import union_kind,project
    if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:shuffle_value(emitter,node,Expression(code,kind),stream))
    from .native_types import TupleType,TupleSequenceType
    if isinstance(value.kind,ListType):target=value.code
    elif isinstance(value.kind,ArrayType):target=value.code+'.0'
    elif isinstance(value.kind,(TupleType,TupleSequenceType))or value.kind in {'str','bytes'}:
        # Random.shuffle draws randbelow(len) for the last index, then the item assignment fails;
        # shorter sequences run no iteration.
        if isinstance(value.kind,TupleType):length=str(len(value.kind.fields))+'_usize'
        elif value.kind=='str'and emitter.model.string_mode!='ascii':length='('+value.code+').codepoint_len()'
        else:length='('+value.code+').len()'
        name='tuple'if isinstance(value.kind,(TupleType,TupleSequenceType))else value.kind
        emitter.model.native_random_immutable_shuffle=True
        return emitter.at('class_random_shuffle_immutable('+stream+','+length+',"'+name+'")',node)
    else:raise ClassUnsupported(node,'random.shuffle() receiver storage is not a native mutable sequence',proof='native random shuffle storage')
    return emitter.at('class_random_shuffle('+stream+',&mut *('+target+').borrow_mut())',node)


def real_value(emitter,node,value):
    """The f64 of an int or float argument."""
    from .native_classes import Expression
    from .native_unions import union_kind,project
    from .native_float_identity import raw
    from .native_float_constructor import frame_value
    if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:real_value(emitter,node,Expression(code,kind)))
    return frame_value(emitter,raw(emitter,value),node)


def weights_value(emitter,node,value):
    """Option<Vec<f64>> of a weights argument (None when it is None)."""
    from .native_classes import Expression
    from .native_unions import union_kind,project
    if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:weights_value(emitter,node,Expression(code,kind)))
    if value.kind=='none':return 'None::<Vec<f64>>'
    item=emitter.fresh();items=emitter.fresh()
    each=real_value(emitter,node,Expression(item+'.clone()',value.kind.element))
    borrowed='('+value.code+').borrow()'if isinstance(value.kind,ListType)else'('+value.code+').as_slice()'
    return ('{let '+items+'='+borrowed+';let mut weights=Vec::<f64>::with_capacity('+items+'.len());'
            'for '+item+' in '+items+'.iter(){weights.push('+each+');}Some(weights)}')


def choices_value(emitter,node,values,wanted,stream):
    """CPython's Random.choices: floor(random() * n), or bisect over cumulative weights."""
    from .native_classes import Expression
    from .native_unions import project,union_kind
    count=emitter.fresh();weights=emitter.fresh();cumulative=emitter.fresh()
    setup='let '+count+'='+index_value(emitter,node,values['k'])+';'
    plain=all(kind=='none'for kind in alternatives(values['weights'].kind))
    source=values['cum_weights']if plain else values['weights']
    setup+='let '+weights+'='+weights_value(emitter,node,source)+';let '+cumulative+'='+('true'if plain else'false')+';'
    from .native_types import TupleType,union_type
    from .native_classes import domain
    def chosen(kind,code):
        items=emitter.fresh()
        if domain(kind)=='range':
            body=('{let '+items+'=&('+code+');let indices='+emitter.at('class_random_range_len('+items+').and_then(|length|class_random_choices('+stream+',length,'+_i128(emitter,count)+','+weights+','+cumulative+'))',node)+';'
                  'class_list(indices.iter().map(|&index|'+_range_item(emitter,items)+').collect::<Vec<NativeInt>>())}')
            return emitter.coerce(Expression(body,ListType('int')),wanted,node)
        if isinstance(kind,TupleType):
            element=union_type(*kind.fields)if kind.fields else EMPTY;owner=emitter.fresh()
            parts=','.join(emitter.coerce(Expression(owner+'.'+str(position)+'.clone()',field),element,node)for position,field in enumerate(kind.fields))
            borrowed='{let '+owner+'=&('+code+');vec!['+parts+']}'
            kind=ListType(element)
        else:borrowed='('+code+').borrow()'if isinstance(kind,ListType)else'('+code+').as_slice()'
        body=('{let '+items+'='+borrowed+';let indices='+emitter.at('class_random_choices('+stream+','+items+'.len(),'+_i128(emitter,count)+','+weights+','+cumulative+')',node)+';'
              'class_list(indices.iter().map(|&index|'+items+'[index].clone()).collect::<Vec<_>>())}')
        return emitter.coerce(Expression(body,ListType(kind.element)),wanted,node)
    population=values['population']
    body=project(population.kind,population.code,chosen)if union_kind(population.kind)else chosen(population.kind,population.code)
    return '{'+setup+body+'}'


def sample_value(emitter,node,values,wanted,stream):
    """CPython's Random.sample: pool swaps for small populations, else rejection."""
    from .native_classes import Expression,domain
    from .native_class_builtins import _error,_type_name
    from .native_types import EmptyType,TupleType
    from .native_unions import project,union_kind
    count=values['k']

    def sampled(kind,code):
        if isinstance(kind,EmptyType):return 'native_empty::<'+emitter.rust_type(wanted)+'>('+code+')'
        if domain(kind)in NONSEQUENCE_POPULATIONS:
            return _error(emitter,node,wanted,'"TypeError: Population must be a sequence.  For dicts or sets, use sorted(d).".to_owned()').code
        source,size,index=emitter.fresh(),emitter.fresh(),emitter.fresh()
        if domain(kind)=='range':
            borrowed='&('+code+')'
            length=emitter.at('class_random_range_len('+source+')',node)
            item=emitter.coerce(Expression(_range_item(emitter,source,index),'int'),wanted.element,node)
        elif isinstance(kind,TupleType):
            borrowed='&('+code+')'
            length=str(len(kind.fields))+'_usize'
            item=fixed_tuple_item(emitter,node,kind,source,index,wanted.element)
        else:
            borrowed='('+code+').borrow()'if isinstance(kind,ListType)else'('+code+').as_slice()'
            length=source+'.len()'
            item=emitter.coerce(Expression(f'{source}[{index}].clone()',kind.element),wanted.element,node)

        def select(count_kind,count_code,limit,prefix):
            value=Expression(count_code,count_kind)
            if isinstance(count_kind,EmptyType):
                return 'native_empty::<'+emitter.rust_type(wanted)+'>('+count_code+')'
            if count_kind=='float':
                real=emitter.fresh()
                # Compare against the exact integer length even when it exceeds binary64 precision.
                message=(f'if 0.0<={real}&&({real}.ceil() as u128)<={limit} as u128{{"TypeError: can\'t multiply sequence by non-int of type \'float\'".to_owned()}}'
                         'else{"ValueError: Sample larger than population or is negative".to_owned()}')
                return f'{{let {real}:f64={emitter.scalar(value).code};'+_error(emitter,node,wanted,message).code+'}'
            if count_kind not in {'int','bool','int_bool'}:
                message='format!("TypeError: \'<=\' not supported between instances of \'int\' and \'{}\'",'+_type_name(emitter,value,node)+')'
                return _error(emitter,node,wanted,message).code
            indices=emitter.fresh()
            number=_i128(emitter,emitter.number(value))
            call=emitter.at(f'class_random_sample_indices({stream},{limit},{number})',node)
            vector=emitter.rust_type(wanted.element)
            selected=item
            if prefix is not None:
                selected=f'{{let {index}=class_random_sample_bucket(&{prefix},{index});{item}}}'
            return f'{{let {indices}={call};class_list({indices}.into_iter().map(|{index}|{selected}).collect::<Vec<{vector}>>())}}'

        from .native_random_counts import emit as emit_counts
        selection=emit_counts(emitter,node,values['counts'],size,
                              lambda limit,prefix:project(count.kind,count.code,
                                  lambda choice,text:select(choice,text,limit,prefix)))
        return f'{{let {source}={borrowed};let {size}={length};{selection}}}'

    population=values['population']
    return project(population.kind,population.code,sampled)if union_kind(population.kind)else sampled(population.kind,population.code)
