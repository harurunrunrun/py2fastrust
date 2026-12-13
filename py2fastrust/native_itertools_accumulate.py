"""Prefix folds use the same typed value and captured-call planners."""
import ast

from .call_semantics import Argument,CallArguments
from .native_types import EmptyType,alternatives


def _cpython_binding_error(count,names):
    """accumulate's argument-binding text from the converting CPython (it depends only on the call shape)."""
    import itertools
    try:
        itertools.accumulate(*([()]+[None]*(count-1)if count else[]),**{name:None for name in names})
    except TypeError as error:
        return 'TypeError: '+str(error)
    return None


def bind(positional,keywords):
    keywords=list(keywords)
    names=[name for name,_ in keywords]
    if len(set(names))==len(names):
        # Only consult CPython when our own binder rejects the shape.
        result=_bind(positional,keywords)
        if result[1] is not None:
            oracle=_cpython_binding_error(len(positional),names)
            if oracle is not None:return None,oracle
        return result
    return _bind(positional,keywords)


def _bind(positional,keywords):
    if len(positional)>2:
        return None,f'TypeError: accumulate() takes at most 2 positional arguments ({len(positional)} given)'
    values=dict(zip(('iterable','func'),positional))
    for name,value in keywords:
        if name not in {'iterable','func','initial'}:
            return None,f"TypeError: accumulate() got an unexpected keyword argument '{name}'"
        if name in values:
            return None,f"TypeError: argument for accumulate() given by name ('{name}') and position ({1 if name=='iterable'else 2})"
        values[name]=value
    if 'iterable'not in values:return None,"TypeError: accumulate() missing required argument 'iterable' (pos 1)"
    return [values['iterable'],values.get('func'),values.get('initial')],None


def _may_start_with_item(record):
    from .native_classes import shape

    return 'none' in alternatives(shape(record.initial))


def _contribute_seed(registry,record,item,node):
    from .native_classes import shape

    seed=record.initial.root()
    if seed.tag is None:return
    if not _may_start_with_item(record):
        registry._contribute(record.element,seed,node)
        return
    registry._contribute(record.element,item,node)
    if seed.tag=='union':
        for branch in seed.args:
            if shape(branch) not in (None,'none'):
                registry._contribute(record.element,branch,node)
    elif seed.tag!='none':
        for kind in alternatives(shape(seed)):
            if kind not in (None,'none'):
                registry._contribute(record.element,registry.model.cell_for_kind(kind),node)


def analyze(model,plan,node,identity,positional,keywords,environment,*,factory):
    from .native_classes import Cell
    from .native_itertools import ToolCall
    values,error=bind(positional,keywords)
    if error:return ToolCall(factory('none'),error=error)
    registry=model.iterators
    record=registry._record(plan,node,'itertools_accumulate')
    from .native_iterator_hints import ABSENT
    record.hint_protocol=ABSENT
    record.adapter=AccumulateState;record.tool='accumulate'
    if record.callback is None:record.callback=Cell()
    if not hasattr(record,'initial'):record.initial=Cell()
    registry._contribute(record.source,values[0],node)
    registry._contribute(record.callback,values[1]if values[1]is not None else Cell('none'),node)
    registry._contribute(record.initial,values[2]if values[2]is not None else Cell('none'),node)
    record.input_types=(registry.source(plan,node,values[0],('accumulate',0),environment=environment),)
    _contribute_seed(registry,record,registry.item(record.input_types[0]),node)
    return ToolCall(factory(record.kind),record)


def emit(emitter,node,identity,call,positional,keywords):
    from .native_classes import Expression,shape
    from .native_unions import project,union_kind
    values,error=bind(positional,keywords);assert error is None
    record=call.iterator;record.emitted=True
    callback=values[1]if values[1]is not None else Expression('()','none')
    initial=values[2]if values[2]is not None else Expression('()','none')
    total=emitter.fresh()
    wanted=shape(record.element)
    total_type=emitter.rust_type(wanted)
    if _may_start_with_item(record):
        def branch(kind,code):
            owned='('+code+').clone()'if union_kind(initial.kind)else code
            return 'None'if kind=='none'else'Some('+emitter.coerce(Expression(owned,kind),wanted,node)+')'
        initial_code=project(initial.kind,initial.code,branch)if union_kind(initial.kind)else branch(initial.kind,initial.code)
        total_type='Option<'+total_type+'>'
        pending=total+'.is_some()'
    else:
        initial_code=emitter.coerce(initial,wanted,node)
        pending='true'
    source=emitter.model.iterators.construct(emitter,node,values[0],kind=record.input_types[0])
    code='{'+f'let {total}:{total_type}={initial_code};'
    code+=f'Rc::new(RefCell::new(ClassIteratorState_{record.index}{{source:{source.code},callback:{callback.code},pending:{pending},total:{total}}}))'+'}'
    return Expression(code,record.kind)


class AccumulateState:
    @staticmethod
    def owned(record):
        from .native_classes import shape
        return (*record.input_types,shape(record.callback),shape(record.initial),shape(record.element))

    @staticmethod
    def demand(registry,plan,node,record,environment,active):
        from .native_classes import Cell,Environment,shape
        from .native_aot_callables import analyze_values
        item=registry.demand(plan,node,Cell(record.input_types[0]),environment,active+(record.index,))
        _contribute_seed(registry,record,item,node)
        if isinstance(shape(item),EmptyType)or shape(item)is None or shape(record.element)is None:return record.element
        for kind in alternatives(shape(record.callback)):
            if kind is None:continue
            if kind=='none':
                result=registry.model.binary(plan,node,ast.Add(),record.element,item,
                    identity=('accumulate_add',record.index),environment=environment)
            else:
                inside=Environment(environment)
                metadata=CallArguments((Argument(record.node),Argument(record.node)),())
                site=analyze_values(registry.model.callable_cells,plan,node,
                    registry.model.cell_for_kind(kind),metadata,[record.element,item],[],inside,
                    identity=('accumulate_callback',record.index,kind))
                record.demands[(plan.index,id(node),kind)]=site
                registry.model.replace_environment(environment,registry.model.join(environment,inside,node,'accumulate_callback'))
                result=site.result
            registry._contribute(record.element,result,node)
        return record.element

    @staticmethod
    def may_call(registry,record,seen):
        from .native_classes import shape,InstanceType
        from .native_types import alternatives
        return (shape(record.callback)!='none'or any(isinstance(kind,InstanceType)for kind in alternatives(shape(record.element)))
                or registry.may_call(record.input_types[0],seen|{record.index}))

    @staticmethod
    def fields(emitter,record):
        from .native_classes import shape
        total=emitter.rust_type(shape(record.element))
        if _may_start_with_item(record):total='Option<'+total+'>'
        return (f'source:{emitter.rust_type(record.input_types[0])},pending:bool,'
                f'total:{total},callback:{emitter.rust_type(shape(record.callback))}')

    @staticmethod
    def pull(registry,emitter,node,value,active):
        from .native_classes import ClassUnsupported,Expression,shape
        from .native_unions import project,union_kind
        from .native_aot_callables import emit_values
        record=value.kind.record;wanted=shape(record.element)
        state,source,item,previous,callback,result=(emitter.fresh()for _ in range(6))
        label='accumulate_pull_'+emitter.fresh()
        nested=registry.pull(emitter,node,Expression(source,record.input_types[0]),active+(record.index,))
        code="'"+label+':{'
        optional_total=_may_start_with_item(record)
        initial=state+'.total.clone()'
        if not optional_total:initial='Some('+initial+')'
        code+='{let mut '+state+'='+value.code+'.borrow_mut();if '+state+'.pending{'+state+'.pending=false;break \''+label+' '+initial+';}}'
        code+='let '+source+'={'+value.code+'.borrow().source.clone()};'
        code+='let Some('+item+')=('+nested.code+')else{break \''+label+' None;};'
        if isinstance(nested.kind,EmptyType):return Expression('{'+code+'match '+item+'{}}}',wanted)
        code+='let ('+previous+','+callback+')={let '+state+'='+value.code+'.borrow();('+state+'.total.clone(),'+state+'.callback.clone())};'
        def branch(kind,code):
            if kind=='none':return emitter.binary(ast.Add(),Expression(previous+'.clone()',wanted),Expression(item,nested.kind),node,wanted,identity=('accumulate_add',record.index)).code
            # A suspended frame pulls at its construction site; the loop that
            # demanded the cursor analyzed the callback at its own node.
            demanded=getattr(emitter,'iterator_demand_node',node)
            site=record.demands.get((emitter.plan.index,id(demanded),kind))
            if site is None:raise ClassUnsupported(node,'the deferred accumulate callback has no matching typed demand proof',proof='deferred accumulate callback demand site')
            return emit_values(emitter,demanded,site,Expression("("+code+").clone()",kind),[Expression(previous+'.clone()',wanted),Expression(item,nested.kind)],[],wanted).code
        operation=project(shape(record.callback),callback,branch)if union_kind(shape(record.callback))else branch(shape(record.callback),callback)
        optional=registry._callback_result(emitter,Expression(operation,wanted))
        step='let Some(value)=('+optional.code+')else{break \''+label+' None;};value'
        stored=result+'.clone()'
        if optional_total:
            code+='let '+result+'=if let Some('+previous+')='+previous+'{'+step+'}else{'+emitter.coerce(Expression(item,nested.kind),wanted,node)+'};'
            stored='Some('+stored+')'
        else:
            code+='let '+result+'={'+step+'};'
        code+=value.code+'.borrow_mut().total='+stored+';Some('+result+')}'
        return Expression('{'+code+'}',wanted)
