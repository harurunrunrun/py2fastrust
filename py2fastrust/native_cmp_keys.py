"""Captured canonical comparison-key factories for native ordering consumers."""
import ast
from dataclasses import dataclass

from .call_semantics import Argument,CallArguments
from .native_types import alternatives,EmptyType


@dataclass(frozen=True)
class CmpKeyType:
    record:object
    _native_stored_reference=True
    _native_reference_cloneable=True
    _native_cmp_key=True
    _native_python_name='functools.KeyWrapper'

    @property
    def _native_kind_tag(self):return 'cmp_key_'+str(self.record.index)

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return (shape(self.record.callback),)


@dataclass(eq=False)
class CmpKey:
    index:int
    callback:object
    result:object=None
    error:str|None=None
    emitted:bool=False


def bind(positional,keywords):
    count=len(positional)+len(keywords)
    if count>1:return None,f'TypeError: cmp_to_key() takes at most 1 argument ({count} given)'
    if positional:return positional[0],None
    value=dict(keywords).get('mycmp')
    if value is None:return None,"TypeError: cmp_to_key() missing required argument 'mycmp' (pos 1)"
    return value,None


def analyze(model,plan,node,identity,metadata,positional,keywords,environment,*,factory):
    from .native_classes import Cell
    callback,error=bind(positional,keywords)
    records=getattr(model,'cmp_key_records',None)
    if records is None:
        records={};model.cmp_key_records=records
        from .native_owned_kinds import register
        register(model,lambda:(CmpKeyType(record)for record in model.cmp_key_records.values()if record.error is None))
    key=plan.index,id(node)
    if key not in records:records[key]=CmpKey(len(records),model.cell(plan,node,identity=('cmp_key_callback',identity)))
    record=records[key];record.error=error
    if error:record.result=factory('none')
    else:
        model.contribute(record.callback,callback,node)
        record.result=factory(CmpKeyType(record))
    return record


def emit(emitter,node,identity,record,positional,keywords):
    from .native import _string
    from .native_classes import Expression,shape
    if record.error:
        return Expression(emitter.at('Err::<(),String>('+_string(record.error)+'.to_owned())',node),'none')
    callback,error=bind(positional,keywords);assert error is None
    record.emitted=True
    return Expression('Rc::new(NativeCmpKey_'+str(record.index)+'{callback:'+emitter.coerce(callback,shape(record.callback),node)+'})',CmpKeyType(record))


def analyze_comparison(model,plan,node,kind,element,environment,*,right=None,identity='sorting_cmp',truth_operator=None):
    from .native_aot_callables import analyze_values
    from .native_classes import Cell,InstanceType,shape

    callback=analyze_values(model.callable_cells,plan,node,kind.record.callback,
        CallArguments((Argument(node),Argument(node)),()),[element,element if right is None else right],[],environment,
        identity=(identity,kind.record.index))
    if truth_operator is not None and any(isinstance(part,InstanceType)for part in alternatives(shape(callback.result))):
        index=('cmp_key_compare_zero',identity,kind.record.index)
        outcome=model.operators.comparison(plan,node,index,truth_operator,callback.result,Cell('int'),
                                           environment,canonical_slots=True)
        if outcome is not None:
            from .native_source_lengths import analyze_truth
            analyze_truth(model,plan,node,outcome,environment,identity=index)
            callback.result_comparison=index
    return callback


def _compare_zero(emitter,node,operator,value):
    from .native import _string
    from .native_classes import ClassUnsupported,Expression,domain
    from .native_class_operators import COMPARISON,COMPARISON_SLOTS
    from .native_unions import union_kind,project
    if union_kind(value.kind):
        return project(value.kind,value.code,lambda kind,code:_compare_zero(emitter,node,operator,Expression(code,kind)))
    if isinstance(value.kind,EmptyType):return 'native_empty::<bool>('+value.code+')'
    symbol=COMPARISON[type(operator)][2]
    tag=domain(value.kind)
    if tag=='float':return '('+emitter.scalar(value).code+')'+symbol+'0.0'
    if tag in {'int','bool','int_bool'}:
        return '('+emitter.number(value)+')'+symbol+emitter.numeric.literal(0)
    if tag=='object'and COMPARISON_SLOTS.intersection(emitter.model.classes[value.kind.name].methods):
        raise ClassUnsupported(node,'the comparison callback returned an object with a rich comparison override; comparing that result with zero is not implemented',types=(('callback result',value.kind),),proof='comparison-result rich ordering protocol')
    if isinstance(operator,(ast.Eq,ast.NotEq)):
        return emitter.comparison(operator,value,Expression(emitter.numeric.literal(0),'int'),node)
    from .native_class_builtins import _type_name
    message=_string("TypeError: '"+symbol+"' not supported between instances of '{}' and 'int'")
    return emitter.at('Err::<bool,String>(format!('+message+','+_type_name(emitter,value,node)+'))',node)


def compare(emitter,node,site,key,operator,left,right):
    from .native_classes import ClassUnsupported,Expression,shape
    from .native_aot_callables import emit_values
    wanted=shape(site.result)
    if wanted is None:
        raise ClassUnsupported(node,'the comparison-key callback result remains unresolved',proof='solved comparison-key callback result')
    callback=Expression('('+key.code+').callback.clone()',shape(key.kind.record.callback))
    value=emit_values(emitter,node,site,callback,[left,right],[],wanted)
    before,result=emitter.capture(value)
    index=getattr(site,'result_comparison',None)
    if index is None:
        return '{'+before+_compare_zero(emitter,node,operator,result)+'}'
    zero=Expression(emitter.literal(0),'int',0)
    compared=emitter.model.operators.emit_comparison(emitter,node,index,operator,result,zero)
    setup,compared=emitter.capture(compared)
    from .native_statement_lifetimes import unbraced_expression
    return '{'+before+setup+unbraced_expression(emitter.truth(compared,node,identity=index))+'}'


def sort(emitter,node,values,element,reverse,key,site):
    from .native_classes import Expression
    from .native_class_calls import entry_result
    record=site.comparators[key.kind]
    first,second,order,error=(emitter.fresh()for _ in range(4))
    decision=compare(emitter,node,record,key,ast.Lt(),
        Expression(values+'['+first+'].clone()',element),Expression(values+'['+second+'].clone()',element))
    comparison='Ok::<bool,NativeError>('+decision+')'
    asynchronous=not entry_result(emitter.model,emitter.plan)
    modes=getattr(emitter.model,'cmp_sort_modes',None)
    if modes is None:modes=set();emitter.model.cmp_sort_modes=modes
    modes.add(asynchronous)
    closure=('async 'if asynchronous else'')+'|'+first+':usize,'+second+':usize|{'+comparison+'}'
    memory='||native_at::<()>(Err("MemoryError: cannot allocate sorting indices".to_owned()),'+str(node.lineno)+','+emitter.location_code()+').unwrap_err()'
    invocation='native_cmp_sort_indices'+('_async'if asynchronous else'')+'('+values+'.len(),'+reverse+','+closure+','+memory+')'+('.await'if asynchronous else'')+'?'
    return ('let(mut '+order+','+error+')='+invocation+';native_cmp_sort_apply(&mut '+values+',&mut '+order+');'
            'if let Some(error)='+error+'{return Err(error);}')


def runtime(model,emitter):
    records=getattr(model,'cmp_key_records',{})
    lines=[]
    for record in records.values():
        if record.error is not None or not record.emitted:continue
        from .native_classes import shape
        lines.append('struct NativeCmpKey_'+str(record.index)+'{callback:'+emitter.rust_type(shape(record.callback))+'}')
    from .native_cmp_wrappers import runtime as wrapper_runtime
    lines.extend(wrapper_runtime(model,emitter))
    modes=getattr(model,'cmp_sort_modes',set())
    if modes:
        from .native_cmp_sorting import kernel
        from importlib.resources import files
        lines.append(files('py2fastrust').joinpath('runtime','native_cmp_sort.rs').read_text(encoding='utf-8'))
        for mode in sorted(modes):
            full=kernel(asynchronous=mode)
            lines.append(full[full.index('async fn native_cmp_gallop_left'if mode else'fn native_cmp_gallop_left'):])
    return '\n'.join(lines)
