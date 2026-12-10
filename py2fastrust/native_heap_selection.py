"""Typed bounded top-k selection with captured source and key protocols.

The public route contract is documented by Python's heapq API. The native
bounded heap uses this project's existing heap helpers and stable ordinals.
"""
import ast
from dataclasses import dataclass,field
from types import SimpleNamespace
from .call_semantics import Argument,CallArguments,FunctionSignature,CallBindingError
from .native_types import EmptyType,alternatives,union_type

NAMES=frozenset({'nlargest','nsmallest'})
SIGNATURE=FunctionSignature.declaration(('n','iterable','key'),default_names=('key',))
INTEGER_COUNTS=frozenset({'int','bool','int_bool'})
BUILTIN_COUNTS=INTEGER_COUNTS|{'float','complex','str','bytes','none'}

@dataclass
class SelectionCall:
    result:object
    binding:object=None
    element:object=None
    key:object=None
    source:object=None
    callback:object=None
    error:str|None=None
    # Shared with the sort emitter: selection keys use builtin orderings only.
    rich_comparisons:dict=field(default_factory=dict)
    # functools.cmp_to_key keys: their analyzed comparison callbacks, as for sorted().
    comparators:dict=field(default_factory=dict)
    extremum_source:object=None


def requires_frames(analysis):
    from .native_module_calls import BuiltinRef
    return any(isinstance(identity,BuiltinRef)and identity.module=='heapq'and identity.name in NAMES
               for facts in analysis.scopes.values()for call in facts.calls.values()for identity in call.identity.alternatives)


def _sites(model):
    if not hasattr(model,'heap_selection_sites'):
        model.heap_selection_sites={}
        from .native_callback_effects import register
        register(model,lambda plan,node:any(key[:2]==(plan.index,id(node))and (site.callback is not None or site.comparators) for key,site in model.heap_selection_sites.items()))
        from .native_owned_kinds import register as register_kinds
        from .native_classes import shape
        register_kinds(model,lambda:(shape(site.callback.result)for site in model.heap_selection_sites.values()if site.callback is not None))
    return model.heap_selection_sites


def _float_count_literal(binding):
    for name,argument in zip(binding.argument_parameters,binding.arguments.evaluation_order):
        expression=argument.expression
        if name=='n'and isinstance(expression,ast.Constant)and type(expression.value)is float:
            return expression.value
    return None


def analyze(model,plan,node,identity,metadata,positional,keywords,environment,*,factory):
    from .native_classes import Cell,Environment,ClassUnsupported,shape
    from .native_aot_callables import analyze_values,binding_error
    try:binding=SIGNATURE.plan(metadata)
    except CallBindingError as error:
        target=SimpleNamespace(signature=SIGNATURE,qualified_name=identity.name,node=None)
        return SelectionCall(factory('none'),error=binding_error(target,metadata,error))
    values=iter(positional+[value for _,value in keywords])
    bound=binding.capture(lambda expression,parameter:next(values),defaults={'key':Cell('none')}).by_name
    count=shape(bound['n'])
    if count is not None and any(kind not in BUILTIN_COUNTS for kind in alternatives(count)):
        raise ClassUnsupported(node,'heap selection count needs a supported builtin type; source comparison and __index__ count protocols are not implemented',types=(('count',count),),proof='integer bounded-selection count and builtin shortcut protocols')
    source=bound['iterable'];inside=Environment(environment)
    from .native_classes import InstanceType
    if shape(source)is not None and any(isinstance(kind,InstanceType)for kind in alternatives(shape(source))):
        # n != 1 consults len(iterable) before iterating it.
        from .native_source_lengths import analyze_length
        measured=Environment(inside)
        analyze_length(model,plan,node,source,measured,identity=('heap_selection_len',identity.name))
        # The n >= len route is sorted(iterable), whose list() consults the length hint after iter().
        from .native_source_lengths import analyze_hint
        analyze_hint(model,plan,node,source,measured,('heap_selection_sorted',identity.name))
        model.replace_environment(inside,model.join(inside,measured,node,('heap_selection_len',identity.name)))
    if getattr(shape(source),'_native_class_generator',False):
        source_kind=shape(source);element=model.generators.demand(plan,node,source,inside)
    else:
        source_kind=model.iterators.source(plan,node,source,('heap_selection',identity.name),environment=inside)
        element=model.iterators.demand(plan,node,Cell(source_kind),inside)
    extremum_source=None
    from .native_source_iteration import SourceNextState
    custom_cursors=[part.record for part in alternatives(source_kind)
                    if getattr(getattr(part,'record',None),'adapter',None) is SourceNextState]
    if (any(kind in {'float','complex'}for kind in alternatives(count))
            and custom_cursors):
        if not isinstance(shape(source),InstanceType)or len(custom_cursors)!=1:
            raise ClassUnsupported(node,'the noninteger count shortcut needs the underlying source iterator identity for repeated __iter__ calls',
                                   proof='source iterator identity across the heap selection shortcut')
        # The shortcut calls min/max with an already-created iterator. For a
        # source iterator, min/max runs that object's __iter__ once more.
        literal=_float_count_literal(binding)
        if literal is None or literal==1.0:
            actual=Cell('object',(custom_cursors[0].instance_kind.name,))
            iteration=('heap_selection_extremum_iter',identity.name)
            extremum_source=model.iterators.source(plan,node,actual,iteration,environment=inside,protocol_identity=iteration)
            final_element=model.iterators.demand(plan,node,Cell(extremum_source),inside)
            joined=Cell()
            model.contribute(joined,element,node)
            model.contribute(joined,final_element,node)
            element=joined
    site=SelectionCall(factory('list',(element,)),binding,element,bound['key'],source_kind,extremum_source=extremum_source)
    _sites(model)[(plan.index,id(node),identity.name)]=site
    key_kinds=[kind for kind in alternatives(shape(site.key))if kind!='none']if shape(site.key)is not None else[]
    if key_kinds and not isinstance(shape(element),EmptyType)and shape(element)is not None:
        from .native_cmp_keys import analyze_comparison
        from .native_cmp_wrappers import factory as cmp_factory
        ordinary=[]
        for kind in key_kinds:
            factory=cmp_factory(kind)
            if factory is None:ordinary.append(kind)
            else:site.comparators[kind]=analyze_comparison(model,plan,node,factory,element,inside,identity=('heap_selection_cmp',identity.name,kind))
        if ordinary:
            callback=model.cell_for_kind(union_type(*ordinary))
            site.callback=analyze_values(model.callable_cells,plan,node,callback,CallArguments((Argument(node),),()),[element],[],inside,identity=('heap_selection_key',identity.name))
    from .native_float_identity import require
    scores=[element] if 'none' in alternatives(shape(site.key)) else []
    if site.callback is not None:scores.append(site.callback.result)
    require(model,plan,node,('scalar_identity','heap_selection',identity.name),*scores)
    model.replace_environment(environment,model.join(environment,inside,node,('heap_selection',identity.name)))
    return site


def emit(emitter,node,identity,site,positional,keywords):
    from .native_classes import Expression,shape
    from .native_class_builtins import _error
    from .native_unions import union_kind,project
    from .native import _string
    wanted=shape(site.result)
    if site.error:return _error(emitter,node,wanted,_string(site.error)+'.to_owned()')
    values=iter(positional+[value for _,value in keywords])
    bound=site.binding.capture(lambda expression,parameter:next(values),defaults={'key':Expression('()','none')}).by_name
    key,count=bound['key'],bound['n']
    literal=_float_count_literal(site.binding)
    if literal is not None and count.kind=='float':
        count=Expression(count.code,count.kind,literal)
    def selected(key,count):
        from .native_heap_selection_emit import emit_selected
        return emit_selected(emitter,node,identity,site,count,bound['iterable'],key,wanted)
    def keys(count):
        return (project(key.kind,key.code,lambda kind,text:selected(Expression('('+text+').clone()',kind),count))
                if union_kind(key.kind)else selected(key,count))
    code=(project(count.kind,count.code,lambda kind,text:keys(Expression('('+text+').clone()',kind)))
          if union_kind(count.kind)and any(part not in INTEGER_COUNTS for part in alternatives(count.kind))
          else keys(count))
    return Expression(code,wanted)
