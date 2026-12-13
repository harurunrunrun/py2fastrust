"""Captured builtin-list bisection sharing the ordinary typed Rust kernels."""
import ast
from dataclasses import dataclass
from .call_semantics import FunctionSignature,CallBindingError

NAMES=frozenset({'bisect','bisect_left','bisect_right','insort','insort_left','insort_right'})
SIGNATURE=FunctionSignature.declaration(('a','x','lo','hi'),keyword_only=('key',),default_names=('lo','hi','key'))

@dataclass
class BisectCall:
    result:object
    binding:object=None
    error:str|None=None
    key:object=None
    key_argument:object=None
    callback:object=None


def _contribute(model,destination,value,node):
    if not model.namespace.contribute(destination,value,node,force=True):model.contribute(destination,value,node)


def _sites(model):
    if not hasattr(model,'bisect_key_sites'):
        model.bisect_key_sites={}
        from .native_callback_effects import register
        register(model,lambda plan,node:any(key[:2]==(plan.index,id(node))and site.callback is not None for key,site in model.bisect_key_sites.items()))
    return model.bisect_key_sites


def requires_keys(unit,analysis):
    from .native_module_calls import BuiltinRef
    for facts in analysis.scopes.values():
        for call in facts.calls.values():
            if not any(isinstance(identity,BuiltinRef)and identity.module=='bisect'and identity.name in NAMES for identity in call.identity.alternatives):continue
            for name,value in call.keywords:
                if name=='key'and(value.unknown or value.unbound or value.alternatives!=frozenset({'none'})):return True
    return False


class BisectAdapter:
    NAMES=NAMES

    @staticmethod
    def analyze(model,plan,node,identity,call_arguments,arguments,keywords,environment,*,factory):
        from .native_classes import Cell,ClassUnsupported,shape,domain
        from .native_types import alternatives
        from .native_union_sequences import branches
        mutating=identity.name.startswith('insort')
        result=factory('none'if mutating else'int')
        try:binding=SIGNATURE.plan(call_arguments)
        except CallBindingError as error:
            message=_binding_error(identity.name,len(arguments),[name for name,_ in keywords])
            if message is None:
                raise ClassUnsupported(node,'bisect argument binding needs its captured C-API TypeError adapter: '+str(error),proof='bisection signature error transport')from None
            from .native_types import EMPTY
            site=BisectCall(factory(EMPTY),None);site.error=message
            _sites(model)[(plan.index,id(node),identity.name)]=site
            return site
        values=iter(arguments+[value for _,value in keywords])
        bound=binding.capture(lambda expression,parameter:next(values),defaults={'lo':Cell('int'),'hi':Cell('none'),'key':Cell('none')}).by_name
        sealed={'int','bool','int_bool','none','float','str','bytes','list','tuple','tuple_sequence','range','function','dict','set','dict_view','iterator','globals_dict'}
        for parameter in('lo','hi'):
            for kind in alternatives(shape(bound[parameter])):
                if kind is not None and domain(kind)not in sealed:
                    raise ClassUnsupported(node,'this bisection bound needs its user __index__ method; that index conversion adapter is not implemented',types=((parameter,kind),),proof='bisection integer index protocol')
        for kind in alternatives(shape(bound['a'])):
            if kind is not None and not mutating and _sequence_view(model,kind)is not None:continue
            if kind is not None and domain(kind)not in {'list','int','bool','int_bool','float','none','function'}:
                raise ClassUnsupported(node,'this bisection member adapter requires builtin list storage; other sequence subscription/insert protocols need their own adapter',types=(('sequence',kind),),proof='bisection sequence storage')
        if mutating:
            for source in branches(bound['a']):
                if source.tag=='list':_contribute(model,source.args[0],bound['x'],node)
        site=BisectCall(result,binding,key=bound['key'])
        sites=_sites(model);sites[(plan.index,id(node),identity.name)]=site
        key_kinds=[kind for kind in alternatives(shape(bound['key']))if kind!='none']if shape(bound['key'])is not None else[]
        if shape(bound['key'])=='none':
            from .native_bisect_instances import analyze as analyze_instances
            analyze_instances(model,plan,node,identity,bound,environment)
        if key_kinds:
            from .native_types import union_type,EmptyType
            from .native_classes import Environment
            from .call_semantics import Argument,CallArguments
            from .native_aot_callables import analyze_values
            item=model.cell(plan,node,identity=('bisect_key_argument',identity.name))
            for source in branches(bound['a']):
                if source.tag=='list':_contribute(model,item,source.args[0],node)
            if mutating:_contribute(model,item,bound['x'],node)
            site.key_argument=item
            if shape(item)is not None and not isinstance(shape(item),EmptyType):
                callback=model.cell_for_kind(union_type(*key_kinds))
                inside=Environment(environment)
                site.callback=analyze_values(model.callable_cells,plan,node,callback,
                    CallArguments((Argument(node),),()),[item],[],inside,identity=('bisect_key',identity.name))
                model.replace_environment(environment,model.join(environment,inside,node,('bisect_key',identity.name)))
        return site

    @staticmethod
    def emit(emitter,node,identity,record,arguments,keywords):
        from .native_classes import Expression,shape
        from .native_unions import project,union_kind
        from .native_class_builtins import _type_name,_error
        from .native import _string
        mutating=identity.name.startswith('insort');right=not identity.name.endswith('_left')
        wanted=shape(record.result)
        if getattr(record,'error',None):
            return Expression(emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+_string(record.error)+'.to_owned())',node),wanted)
        source=iter(arguments+[value for _,value in keywords])
        bound=record.binding.capture(lambda expression,parameter:next(source),defaults={'lo':Expression(emitter.literal(0),'int',0),'hi':Expression('()','none'),'key':Expression('()','none')}).by_name
        def index(value,parameter):
            if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:index(Expression('('+code+').clone()',kind),parameter))
            if value.kind=='none'and parameter=='hi':return 'None'
            if value.kind in {'int','bool','int_bool'}:
                helper='native_bisect_hi_index'if parameter=='hi'else'native_bisect_index'
                return 'Some('+emitter.at(helper+'(&('+emitter.number(value)+'))',node)+')'
            template="TypeError: argument should be integer or None, not '{}'"if parameter=='hi'else"TypeError: '{}' object cannot be interpreted as an integer"
            return emitter.at('Err::<Option<isize>,String>(format!('+_string(template)+','+_type_name(emitter,value,node)+'))',node)
        emitter.model.native_frame_bisect=True
        before='';bounds=[]
        for parameter in('lo','hi'):
            temporary=emitter.fresh();before+='let '+temporary+'='+index(bound[parameter],parameter)+';';bounds.append(temporary)
        def leaf(owner):
            if owner.kind in {'int','bool','int_bool','float','none','function'}or getattr(owner.kind,'_native_function_reference',False):
                typename=_type_name(emitter,owner,node)
                length_error='format!(\"TypeError: object of type \'{}\' has no len()\",'+typename+')'
                item_error='format!(\"TypeError: \'{}\' object does not support indexing\",'+typename+')'
                message='if '+bounds[0]+'.unwrap_or(0)<0{\"ValueError: lo must be non-negative\".to_owned()}else if '+bounds[1]+'.is_none()||'+bounds[1]+'==Some(-1){'+length_error+'}else{'+item_error+'}'
                return _error(emitter,node,wanted,message).code
            if not mutating and _sequence_view(emitter.model,owner.kind)is not None:
                return _emit_sequence(emitter,node,owner,bound['x'],bounds,right)
            from .native_bisect_instances import emit as emit_instances
            instances=emit_instances(emitter,node,identity,owner,bound['x'],bounds,wanted)
            if instances is not None:return instances
            element=owner.kind.element
            item=bound['x'];comparator=_checked_advance(emitter,element,element if mutating else item.kind,node,right)
            view='&mut ('+owner.code+').borrow_mut()'if mutating else'&('+owner.code+').borrow()'
            item_code=emitter.coerce(item,element,node)if mutating else'&('+item.code+')'
            name='native_bisect_insert_checked'if mutating else'native_bisect_search_checked'
            emitter.model.native_frame_bisect=True
            code=emitter.at(name+'('+view+','+item_code+','+','.join(bounds)+','+comparator+')',node)
            if not mutating:code='class_from_usize('+code+')'
            return code
        owner=bound['a']
        def selected(key):
            if key.kind!='none':return _emit_keyed(emitter,node,identity,record,owner,bound['x'],key,bounds,wanted)
            return project(owner.kind,owner.code,lambda kind,code:leaf(Expression('('+code+').clone()',kind)))if union_kind(owner.kind)else leaf(owner)
        key=bound['key']
        code=project(key.kind,key.code,lambda kind,text:selected(Expression('('+text+').clone()',kind)))if union_kind(key.kind)else selected(key)
        return Expression('{'+before+code+'}',wanted)


def _sequence_view(model,kind):
    """Element kind of a non-list sequence that bisect searches through __getitem__/__len__."""
    from .native_types import TupleType,TupleSequenceType
    if getattr(kind,'_native_named_tuple',False):return None
    if isinstance(kind,TupleSequenceType):return kind.element
    if isinstance(kind,TupleType)and kind.fields and all(field==kind.fields[0]for field in kind.fields):return kind.fields[0]
    if kind=='bytes':return 'int'
    if kind=='str'and model.string_mode=='ascii':return 'str'
    return None


def _emit_sequence(emitter,node,owner,item,bounds,right):
    """bisect over tuples, bytes and (ASCII) str: items read by index and compared with <."""
    import ast
    from .native_classes import Expression
    from .native_types import TupleType,TupleSequenceType
    kind=owner.kind;element=_sequence_view(emitter.model,kind)
    held,a,b=emitter.fresh(),emitter.fresh(),emitter.fresh()
    if isinstance(kind,TupleSequenceType):
        setup='let '+held+'=('+owner.code+').clone();';view=held+'.as_slice()';value=Expression('(*'+a+').clone()',element)
        rust=emitter.rust_type(element)
    elif isinstance(kind,TupleType):
        fields=','.join('('+owner.code+').'+str(index)+'.clone()'for index in range(len(kind.fields)))
        setup='let '+held+'=['+fields+'];';view='&'+held+'[..]';value=Expression('(*'+a+').clone()',element);rust=emitter.rust_type(element)
    elif kind=='bytes':
        setup='let '+held+'=('+owner.code+').clone();';view='&'+held+'[..]';rust='u8'
        number='Int::from_i128(*'+a+' as i128)'if emitter.model.integer=='bigint'else'(*'+a+' as NativeInt)'
        value=Expression(number,'int')
    else:
        setup='let '+held+'=('+owner.code+').clone();';view=held+'.as_str().as_bytes()';rust='u8'
        value=Expression('NativeText::from((*'+a+' as char).to_string())','str')
    x=Expression('(*'+b+').clone()',item.kind)
    test=(emitter.comparison(ast.Lt(),x,value,node)if right else emitter.comparison(ast.Lt(),value,x,node))
    if right:test='!('+test+')'
    advance='|'+a+':&'+rust+','+b+':&'+emitter.rust_type(item.kind)+'|->Result<bool,String>{Ok('+test+')}'
    emitter.model.native_frame_bisect=True
    code=emitter.at('native_bisect_search_checked('+view+',&('+item.code+'),'+','.join(bounds)+','+advance+')',node)
    return '{'+setup+'class_from_usize('+code+')}'


def _emit_keyed(*arguments):
    from .native_bisect_keys import emit
    return emit(*arguments)


def _checked_advance(emitter,element,item,node,right):
    from .native import _string
    from .native_classes import Expression,ClassUnsupported,domain
    from .native_types import EmptyType,TupleType,TupleSequenceType,immutable
    from .native_unions import project
    from .native_bisect import _advance
    from .native_frame_heapq import Comparator
    from .native_class_builtins import _type_name
    from .native_union_sequences import INTEGRAL,SEQUENCES,NONINDEXABLE
    left,right_name=emitter.fresh(),emitter.fresh()
    numeric=INTEGRAL|{'float'}
    sealed=numeric|SEQUENCES|NONINDEXABLE|{'range','globals_dict'}
    def leaf(a,x,b,y):
        numeric_pair=a in numeric and b in numeric
        text_pair=a==b and a in {'str','bytes'}
        tuple_pair=isinstance(a,(TupleType,TupleSequenceType))and isinstance(b,(TupleType,TupleSequenceType))
        if isinstance(a,EmptyType)or isinstance(b,EmptyType):return 'Ok(false)'
        if numeric_pair or text_pair or tuple_pair and immutable(a)and immutable(b):
            compare=_advance(Comparator(emitter),a,b,node,right)
            temporary=emitter.fresh()
            return '{let '+temporary+':fn(&'+emitter.rust_type(a)+',&'+emitter.rust_type(b)+')->bool='+compare+';Ok('+temporary+'(&('+x+'),&('+y+')))}'
        fraction=_fraction_leaf(emitter,node,a,x,b,y,right)
        if fraction is not None:return fraction
        da,db=domain(a),domain(b)
        incompatible=(da in sealed and db in sealed and not {da,db}<=numeric
                      and not {da,db}<={'tuple','tuple_sequence'}
                      and not(da==db and da not in {'none','function','range','globals_dict'}))
        if incompatible:
            first=Expression(y,b)if right else Expression(x,a)
            second=Expression(x,a)if right else Expression(y,b)
            template="TypeError: '<' not supported between instances of '{}' and '{}'"
            return 'Err(format!('+_string(template)+','+_type_name(emitter,first,node)+','+_type_name(emitter,second,node)+'))'
        raise ClassUnsupported(node,'these bisection alternatives need mutable/custom ordering or an identity-aware tuple comparator; no exception-aware adapter for that pair is implemented',types=(('element',a),('item',b)),proof='bisection per-visited-element comparison protocol')
    body=project(element,'(*'+left+')',lambda a,x:project(item,'(*'+right_name+')',lambda b,y:leaf(a,x,b,y)))
    return '|'+left+':&'+emitter.rust_type(element)+','+right_name+':&'+emitter.rust_type(item)+'|->Result<bool,String>{'+body+'}'


def _fraction_leaf(emitter,node,a,x,b,y,right):
    """Fraction against a Fraction, int or float: Fraction._richcmp is a total, non-raising order here."""
    import ast
    from .native_fractions import FRACTION,RATIONALS,comparison
    from .native_classes import Expression
    from .native_types import TupleType
    def rational_tuple(kind):
        return isinstance(kind,TupleType)and all(field in RATIONALS|{'str','bytes','none'}or rational_tuple(field)for field in kind.fields)
    def holds_fraction(kind):
        return kind==FRACTION or isinstance(kind,TupleType)and any(holds_fraction(field)for field in kind.fields)
    if rational_tuple(a)and rational_tuple(b)and(holds_fraction(a)or holds_fraction(b)):
        first,second=Expression('('+x+').clone()',a),Expression('('+y+').clone()',b)
        test=emitter.comparison(ast.Lt(),second,first,node)if right else emitter.comparison(ast.Lt(),first,second,node)
        return 'Ok('+('!('+test+')'if right else test)+')'
    if FRACTION not in {a,b}or not {a,b}<=RATIONALS|{'float'}:return None
    first,second=Expression('('+x+')',a),Expression('('+y+')',b)
    test=comparison(emitter,node,ast.Lt(),second,first)if right else comparison(emitter,node,ast.Lt(),first,second)
    return 'Ok('+('!('+test+')'if right else test)+')'


def runtime(model):
    if not getattr(model,'native_frame_bisect',False):return ''
    from .native_bisect import helpers
    return helpers({'i64':64,'i128':128,'bigint':0}[model.integer],checked=True)


def _binding_error(name,count,names):
    """The converting CPython's _bisect argument-clinic TypeError for this call shape, or None."""
    import bisect
    try:
        getattr(bisect,name)(*([None]*count),**{key:None for key in names})
    except TypeError as error:
        return 'TypeError: '+str(error)
    except Exception:
        return None
    return None
