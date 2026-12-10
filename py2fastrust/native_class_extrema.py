"""Single-pass extrema over captured candidates and canonical key callbacks."""
import ast
from dataclasses import dataclass,field

from .call_semantics import Argument,CallArguments
from .references import BuiltinIdentity
from .native_types import EMPTY,EmptyType,alternatives,union_type


@dataclass
class ExtremaSite:
    element:object
    key:object
    source:object=None
    callback:object=None
    error:str|None=None
    rich:object=None
    comparators:dict=field(default_factory=dict)


def _sites(model):
    if not hasattr(model,'extrema_sites'):model.extrema_sites={}
    return model.extrema_sites


def requires_frames(unit,analysis):
    nodes={unit.ordinal(node):node for node in ast.walk(unit.tree)}
    for facts in analysis.scopes.values():
        for site,fact in facts.calls.items():
            if not any(BuiltinIdentity(name)in fact.identity.alternatives for name in ('min','max')):continue
            node=nodes.get(site)
            if isinstance(node,ast.Call)and any(keyword.arg!='key'or not isinstance(keyword.value,ast.Constant)or keyword.value.value is not None for keyword in node.keywords):return True
            # Mixed int/float candidates keep the original winning object; only
            # the framed extrema adapter compares and returns those alternatives.
            if isinstance(node,ast.Call)and _mixed_numeric([facts.expressions.get(unit.ordinal(argument))for argument in node.args]):return True
            # A mutable winner (for example one row of a list of lists) must be
            # returned as the same object; the ordinary result handler only
            # carries immutable values, the framed adapter shares the handle.
            if isinstance(node,ast.Call)and _mutable_candidates([facts.expressions.get(unit.ordinal(argument))for argument in node.args]):return True
    return False


def _mutable_candidates(kinds):
    from .native_types import ListType,TupleType,TupleSequenceType,alternatives,immutable
    candidates=[]
    if len(kinds)==1:
        for choice in alternatives(kinds[0]):
            if isinstance(choice,(ListType,TupleSequenceType)):candidates.append(choice.element)
            elif isinstance(choice,TupleType):candidates.extend(choice.fields)
    else:candidates=kinds
    return any(kind is not None and not immutable(kind)for candidate in candidates for kind in alternatives(candidate))


def _mixed_numeric(kinds):
    from .native_types import ListType,TupleType,TupleSequenceType,alternatives
    leaves=set()
    def visit(kind):
        for choice in alternatives(kind):
            if isinstance(choice,(ListType,TupleSequenceType)):visit(choice.element)
            elif isinstance(choice,TupleType):
                for field in choice.fields:visit(field)
            elif isinstance(choice,str):leaves.add(choice)
    for kind in kinds:visit(kind)
    return 'float'in leaves and bool(leaves&{'int','bool','int_bool'})


def binding_error(name,count,keywords):
    if not count:return f'TypeError: {name} expected at least 1 argument, got 0'
    if len(keywords)>2:return f'TypeError: {name}() takes at most 2 keyword arguments ({len(keywords)} given)'
    for key in keywords:
        if key not in {'key','default'}:return f'TypeError: {name}() got an unexpected keyword argument {key!r}'
    if count>1 and 'default'in keywords:return f'TypeError: Cannot specify a default for {name}() with multiple positional arguments'
    return None


def _contribute(model,destination,value,node):
    if not model.namespace.contribute(destination,value,node,force=True):model.contribute(destination,value,node)


def analyze(model,plan,node,name,arguments,keywords,environment,*,factory):
    from .native_classes import Cell,shape,Environment,InstanceType
    values=dict(keywords);error=binding_error(name,len(arguments),values)
    element=model.cell(plan,node,identity=('extrema_element',name))
    site=ExtremaSite(element,values.get('key',Cell('none')),error=error)
    _sites(model)[(plan.index,id(node),name)]=site
    if error:return factory('none')
    if len(arguments)==1:
        source=arguments[0]
        if not getattr(shape(source),'_native_class_generator',False):
            site.source=model.iterators.source(plan,node,source,('extrema',name),environment=environment)
            source=Cell(site.source)
        _contribute(model,element,model.iterators.demand(plan,node,source,environment),node)
    else:
        for value in arguments:_contribute(model,element,value,node)
    result=factory()
    _contribute(model,result,element,node)
    if 'default'in values:_contribute(model,result,values['default'],node)
    key_kinds=[kind for kind in alternatives(shape(site.key))if kind!='none']if shape(site.key)is not None else[]
    from .native_cmp_wrappers import factory as cmp_factory,may_compare
    ordinary=[kind for kind in key_kinds if cmp_factory(kind) is None]
    if key_kinds and not isinstance(shape(element),EmptyType):
        from .native_aot_callables import analyze_values
        from .native_cmp_keys import analyze_comparison
        inside=Environment(environment)
        for kind in key_kinds:
            factory_kind=cmp_factory(kind)
            if factory_kind is not None:
                site.comparators[kind]=analyze_comparison(model,plan,node,factory_kind,element,inside,identity=('extrema_cmp',name,kind))
        if ordinary:
            callback=model.cell_for_kind(union_type(*ordinary))
            site.callback=analyze_values(model.callable_cells,plan,node,callback,
                CallArguments((Argument(node),),()),[element],[],inside,identity=('extrema_key',name))
        model.replace_environment(environment,model.join(environment,inside,node,('extrema_key',name)))
    # min_max: PyObject_RichCompareBool(item, best, Py_LT/Py_GT) may call source rich comparisons.
    score=element if 'none'in alternatives(shape(site.key)) else(site.callback.result if site.callback is not None else None)
    if score is not None and shape(score)is not None and (may_compare(shape(score))or any(isinstance(kind,InstanceType)for kind in alternatives(shape(score)))):
        inside=Environment(environment)
        index=('extrema_less',name);truth=('extrema_truth',name)
        compared=model.operators.comparison(plan,node,index,ast.Lt()if name=='min'else ast.Gt(),score,score,inside)
        if compared is not None:
            from .native_source_lengths import analyze_truth
            analyze_truth(model,plan,node,compared,inside,identity=truth)
            model.replace_environment(environment,model.join(environment,inside,node,('extrema_comparison',name)))
            site.rich=(index,truth)
    # Tuple candidates compare items by identity, then equality, as sorting does.
    from .native_float_identity import require
    for branch in alternatives(shape(site.key)):
        value=element if branch=='none'else(site.callback.result if branch in ordinary and site.callback is not None else None)
        if value is not None:require(model,plan,node,('extrema',name,branch),value)
    return result


def kinds(model):
    from .native_classes import shape
    for site in _sites(model).values():
        yield shape(site.element)
        if site.callback is not None:yield shape(site.callback.result)


def snapshot(model):
    from .native_classes import shape
    return tuple((key,shape(site.element),shape(site.key),None if site.callback is None else shape(site.callback.result))for key,site in sorted(_sites(model).items()))


def emit(emitter,node,name,arguments,keywords,wanted):
    from .native_classes import Expression
    from .native_unions import project,union_kind
    site=_sites(emitter.model)[(emitter.plan.index,id(node),name)]
    if site.error:
        from .native_class_builtins import _error
        from .native import _string
        return _error(emitter,node,wanted,_string(site.error)+'.to_owned()')
    key=keywords.get('key',Expression('()','none'))
    if union_kind(key.kind):
        code=project(key.kind,key.code,lambda kind,code:_select(emitter,node,name,site,arguments,keywords,Expression('('+code+').clone()',kind),wanted).code)
        return Expression(code,wanted)
    return _select(emitter,node,name,site,arguments,keywords,key,wanted)


def _select(emitter,node,name,site,arguments,keywords,key,wanted):
    from .native_classes import Expression,shape,ClassUnsupported
    from .native_class_builtins import _error
    from .native import _string
    element=shape(site.element)
    if element is None:raise ClassUnsupported(node,'the min/max iterable element representation remains unresolved',proof='solved extrema candidate representation')
    comparator=site.comparators.get(key.kind)
    callback_kind=element if key.kind=='none'or comparator is not None else shape(site.callback.result)if site.callback is not None else'none'
    if callback_kind is None:raise ClassUnsupported(node,'the min/max key callback result representation remains unresolved',proof='solved extrema key result')
    best=emitter.fresh();saved=emitter.fresh();key_saved=emitter.fresh()
    setup=f'let mut {best}:Option<({emitter.rust_type(element)},{emitter.rust_type(callback_kind)})>=None;'
    def append_item(e,item):
        if isinstance(item.kind,EmptyType):return 'match '+item.code+'{};'
        before,candidate=e.capture(Expression(e.coerce(item,element,node),element))
        if key.kind=='none'or comparator is not None:computed=Expression(candidate.code+'.clone()',element)
        else:
            from .native_aot_callables import emit_values
            computed=emit_values(e,node,site.callback,Expression('('+key.code+').clone()',key.kind),[Expression(candidate.code+'.clone()',element)],[],callback_kind)
        more,score=e.capture(computed)
        operator=ast.Lt()if name=='min'else ast.Gt()
        candidate_score,saved_score=Expression(score.code+'.clone()',callback_kind),Expression(key_saved+'.clone()',callback_kind)
        rich=getattr(site,'rich',None)
        if comparator is not None:
            from .native_cmp_keys import compare
            from .native_cmp_wrappers import factory_value
            decision=compare(e,node,comparator,factory_value(key),operator,candidate_score,saved_score)
        elif rich is not None:
            compared=e.model.operators.emit_comparison(e,node,rich[0],operator,candidate_score,saved_score)
            prefix,compared=e.capture(compared)
            decision='{'+prefix+e.truth(compared,node,identity=rich[1])+'}'
        else:decision=e.comparison(operator,candidate_score,saved_score,node)
        return before+more+f'let replace=match &{best}{{Some((_,{key_saved}))=>{decision},None=>true}};if replace{{{best}=Some(({candidate.code},{score.code}));}}'
    if len(arguments)>1:
        body=''.join(append_item(emitter,value)for value in arguments)
    elif getattr(arguments[0].kind,'_native_class_generator',False):
        body=emitter.model.generators.consume(emitter,node,'extrema',arguments[0],[],{},'none',append_item=append_item).code+';'
    else:
        source=emitter.model.iterators.construct(emitter,node,arguments[0],kind=site.source)
        before,source=emitter.capture(source);pulled=emitter.model.iterators.pull(emitter,node,source);current=emitter.fresh()
        body=before+f'loop{{let Some({current})=({pulled.code})else{{break;}};'+append_item(emitter,Expression(current,pulled.kind))+'}'
    present=emitter.coerce(Expression(saved,element),wanted,node)
    absent=(emitter.coerce(keywords['default'],wanted,node)if'default'in keywords else _error(emitter,node,wanted,_string(f'ValueError: {name}() iterable argument is empty')+'.to_owned()').code)
    return Expression('{'+setup+body+f'match {best}{{Some(({saved},_))=>{present},None=>{absent}}}'+'}',wanted)
