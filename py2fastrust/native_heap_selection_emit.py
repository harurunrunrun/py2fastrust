"""Native selection kernels retain at most the requested number of entries."""
import ast
from .native_types import EmptyType,alternatives


def _length(emitter,node,source,identity=None,*,buffers=False):
    from .native_classes import Expression,domain,InstanceType
    from .native_unions import union_kind,project
    if union_kind(source.kind):return project(source.kind,source.code,lambda kind,text:_length(emitter,node,Expression('('+text+').clone()',kind),identity,buffers=buffers))
    if isinstance(source.kind,InstanceType):
        # heapq.nsmallest/nlargest: try: size = len(iterable) except (TypeError, AttributeError): pass
        from .native_source_lengths import emit_optional_length
        return emit_optional_length(emitter,node,source,identity=('heap_selection_len',identity))
    tag=domain(source.kind);owner='('+source.code+')'
    if tag=='dict_view':length=emitter.model.mappings.views.length(emitter,source)
    elif buffers and tag in {'array','bytearray'}:length=owner+'.0.borrow().len()'
    elif buffers and tag=='memoryview':
        from .native_memoryview import length as view_length
        length=view_length(emitter,node,source)
    elif tag in {'list','dict','set','deque'}:length=owner+'.borrow().len()'
    elif tag=='str':length=owner+('.len()'if emitter.model.string_mode=='ascii'else'.codepoint_len()')
    elif tag in {'bytes','tuple_sequence'}:length=owner+'.len()'
    elif tag=='tuple':length=str(len(source.kind.fields))+'_usize'
    elif tag=='range':
        variable=emitter.fresh();size=emitter.fresh()
        if emitter.model.integer=='bigint':
            body=('let one=Int::from_i128(1);let zero=Int::from_i128(0);'
                  'let count=if '+variable+'.step.is_negative(){if '+variable+'.start<='+variable+'.stop{zero}else{'+variable+'.start.sub(&'+variable+'.stop).sub(&one).divmod(&'+variable+'.step.abs()).unwrap().0.add(&one)}}'
                  'else{if '+variable+'.start>='+variable+'.stop{zero}else{'+variable+'.stop.sub(&'+variable+'.start).sub(&one).divmod(&'+variable+'.step).unwrap().0.add(&one)}};'
                  'let '+size+'=count.to_usize().filter(|value|*value<=isize::MAX as usize).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned());')
        else:
            body=('let count:u128=if '+variable+'.step>0{if '+variable+'.start>='+variable+'.stop{0}else{let distance=('+variable+'.stop as u128).wrapping_sub('+variable+'.start as u128);(distance-1)/('+variable+'.step as u128)+1}}'
                  'else{if '+variable+'.start<='+variable+'.stop{0}else{let distance=('+variable+'.start as u128).wrapping_sub('+variable+'.stop as u128);(distance-1)/('+variable+'.step.unsigned_abs()as u128)+1}};'
                  'let '+size+'=usize::try_from(count).ok().filter(|value|*value<=isize::MAX as usize).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned());')
        length='{let '+variable+'=&'+owner+';'+body+emitter.at(size,node)+'}'
    else:return 'None::<usize>'
    return 'Some('+length+')'


def _has_length(kind):
    from .native_classes import domain,InstanceType
    return any(isinstance(choice,InstanceType)or domain(choice)in {'dict_view','list','dict','set','deque','str','bytes','tuple_sequence','tuple','range'}for choice in alternatives(kind))


def emit_selected(emitter,node,identity,site,count,source,key,wanted):
    from .native_classes import Expression,shape,ClassUnsupported
    from .native_aot_callables import emit_values
    from .native_class_sorting import _sort,_ordering
    from .native_heap_selection import INTEGER_COUNTS
    element=shape(site.element)
    if element is None:raise ClassUnsupported(node,'the heap selection element storage remains unresolved',proof='solved selection payload')
    largest=identity.name=='nlargest'
    zero=Expression(emitter.literal(0),'int');one=Expression(emitter.literal(1),'int')
    is_one=emitter.comparison(ast.Eq(),count,one,node)
    size=emitter.fresh();capacity_name=emitter.fresh();snapshot=emitter.fresh()
    has_length=_has_length(source.kind)
    from .native_cmp_wrappers import factory as cmp_factory
    comparison_key=cmp_factory(key.kind) is not None
    score_kind=element if key.kind=='none'or comparison_key else shape(site.callback.result)if site.callback is not None else None
    if score_kind is None and not isinstance(element,EmptyType):raise ClassUnsupported(node,'the heap selection key result storage remains unresolved',proof='solved selection score')
    from .native_float_identity import floating,builtin_container
    partial=not comparison_key and floating(score_kind)
    if partial and not builtin_container(score_kind):
        raise ClassUnsupported(node,'floating heap selection scores require builtin numeric, list or tuple comparison and identity; the custom score comparison protocol is not implemented',types=(('score',score_kind),),proof='identity-aware floating decorated selection')

    def consume(action,hint=False,active=None,*,repeat_iter=False):
        if getattr(source.kind,'_native_class_generator',False):
            body=emitter.model.generators.consume(emitter,node,'eager_member',source,[source],{},'none',append_item=action).code+';'
            return body if active is None else 'if '+active+'{'+body+'}'
        origin=Expression('('+source.code+').clone()',source.kind)if hint else source
        cursor=emitter.model.iterators.construct(emitter,node,origin,kind=site.source)
        before,cursor=emitter.capture(cursor)
        if repeat_iter:
            actual=Expression('{'+cursor.code+'.borrow().source.clone()}',cursor.kind.record.instance_kind)
            iteration=('heap_selection_extremum_iter',identity.name)
            repeated=emitter.model.iterators.construct(emitter,node,actual,kind=site.extremum_source,
                                                       protocol_identity=iteration)
            setup,cursor=emitter.capture(repeated)
            before+=setup
        pulled=emitter.model.iterators.pull(emitter,node,cursor);item=emitter.fresh()
        if hint:
            from .native_source_lengths import emit_hint
            consulted=emit_hint(emitter,node,source,('heap_selection_sorted',identity.name))
            if consulted is not None:before+='let _='+consulted+';'
        loop='loop{let Some('+item+')=('+pulled.code+')else{break;};'+action(emitter,Expression(item,pulled.kind))+'}'
        return before+(loop if active is None else 'if '+active+'{'+loop+'}')
    def snapshot_append(current,item):
        if isinstance(item.kind,EmptyType):return 'match '+item.code+'{};'
        return current.at(snapshot+'.try_reserve(1).map_err(|_|"MemoryError: cannot allocate selection input".to_owned())',node)+';'+snapshot+'.push('+current.coerce(item,element,node)+');'
    def snapshot_sorted(*,truncate=False):
        body='let mut '+snapshot+'=Vec::<'+emitter.rust_type(element)+'>::new();'+consume(snapshot_append,hint=True)
        if isinstance(element,EmptyType):return body
        if comparison_key:
            from .native_heap_selection_cmp import sorted_candidates
            body+=sorted_candidates(emitter,node,site,key,snapshot,element,largest)
            if truncate:body+=snapshot+'.truncate('+capacity_name+');'
        else:body+=_sort(emitter,node,snapshot,element,str(largest).lower(),key,site)
        return body
    def extremum(*,repeat_iter=False):
        if repeat_iter:
            from functools import partial as bind
            collect=bind(consume,repeat_iter=True)
        else:collect=consume
        if isinstance(element,EmptyType):
            return collect(lambda current,item:'match '+item.code+'{};')+'class_list(Vec::<NativeEmpty>::new())'
        if comparison_key:
            from .native_heap_selection_cmp import extremum as cmp_extremum
            return cmp_extremum(emitter,node,site,key,element,largest,collect)
        return _extremum(emitter,node,site,key,element,score_kind,largest,collect)

    if any(part not in INTEGER_COUNTS for part in alternatives(count.kind)):
        from .native_classes import domain
        has_length=has_length or any(domain(part)in {'array','bytearray','memoryview'}for part in alternatives(source.kind))
        source_extremum=lambda:extremum(repeat_iter=site.extremum_source is not None)
        if type(count.constant)is float and count.constant==1.0:
            return '{'+source_extremum()+'}'
        return _noninteger(emitter,node,identity,site,count,source,wanted,is_one,has_length,source_extremum,snapshot_sorted)

    positive=emitter.comparison(ast.Gt(),count,zero,node)
    number=emitter.number(count)
    capacity=(number+'.to_usize().unwrap_or(usize::MAX)'if emitter.model.integer=='bigint'else'usize::try_from('+number+').unwrap_or(usize::MAX)')
    setup='let '+capacity_name+'=if '+positive+'{'+capacity+'}else{0};'
    if has_length:setup+='let '+size+'=if '+is_one+'{None::<usize>}else{'+_length(emitter,node,source,identity.name)+'};'
    def selection():
        if comparison_key:
            from .native_heap_selection_cmp import bounded as cmp_bounded
            bounded=cmp_bounded(emitter,node,site,source,key,element,capacity_name,largest,consume)
        else:
            bounded=_bounded(emitter,node,site,source,key,element,score_kind,capacity_name,largest,consume,_ordering,partial)
        if isinstance(element,EmptyType):return bounded
        # heapq.py: n == 1 is min()/max(), comparing item < best or item > best.
        return 'if '+is_one+'{'+extremum()+'}else{'+bounded+'}'
    if not has_length:
        return '{'+setup+selection()+'}'
    sorted_body=snapshot_sorted(truncate=True)+'class_list('+snapshot+')'
    bounded=selection()
    # A real known length controls the snapshot route, rather than a source spelling.
    full=size+'.is_some_and(|length|'+capacity_name+'>=length)'
    if comparison_key:full='('+emitter.comparison(ast.GtE(),count,zero,node)+')&&'+full
    return '{'+setup+'if '+full+'{'+sorted_body+'}else{'+bounded+'}}'


def _noninteger(emitter,node,identity,site,count,source,wanted,is_one,has_length,extremum,snapshot_sorted):
    from .native import _string
    from .native_class_builtins import _type_name
    from .native_classes import Expression

    # The full-input shortcut sorts before evaluating the invalid slice bound.
    # The bounded route constructs iter(iterable) before Python builds range(n).
    kind_name=_type_name(emitter,count,node)
    if identity.name=='nlargest'and count.kind not in {'float','complex'}:
        message="TypeError: bad operand type for unary -: '{}'"
    else:message="TypeError: '{}' object cannot be interpreted as an integer"
    def error(message):
        return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+message+')',node)
    indexed=error('format!('+_string(message)+','+kind_name+')')
    if not getattr(source.kind,'_native_class_generator',False):
        cursor=emitter.model.iterators.construct(emitter,node,source,kind=site.source)
        indexed='let _='+cursor.code+';'+indexed
    length=emitter.fresh()if has_length else None
    if has_length and count.kind=='float':
        size=emitter.fresh()
        number='Int::from_i128('+size+' as i128)'if emitter.model.integer=='bigint'else'('+size+' as NativeInt)'
        large=emitter.comparison(ast.GtE(),count,Expression(number,'int'),node)
        slicing=error(_string("TypeError: slice indices must be integers or None or have an __index__ method")+'.to_owned()')
        selected='if '+large+'{'+snapshot_sorted()+slicing+'}else{'+indexed+'}'
        indexed='match '+length+'{Some('+size+')=>{'+selected+'},None=>{'+indexed+'}}'
    elif has_length:
        comparison=_string("TypeError: '>=' not supported between instances of '{}' and 'int'")
        selected=error('format!('+comparison+','+kind_name+')')
        indexed='match '+length+'{Some(_)=>{'+selected+'},None=>{'+indexed+'}}'
    if has_length:indexed='let '+length+'='+_length(emitter,node,source,identity.name,buffers=True)+';'+indexed
    if type(count.constant)is float:
        return '{'+indexed+'}'
    return 'if '+is_one+'{'+extremum()+'}else{'+indexed+'}'


def _extremum(emitter,node,site,key,element,score_kind,largest,consume):
    from .native_classes import Expression
    from .native_aot_callables import emit_values
    best=emitter.fresh()
    def append(current,item):
        if isinstance(item.kind,EmptyType):return 'match '+item.code+'{};'
        before,value=current.capture(Expression(current.coerce(item,element,node),element))
        score=Expression(value.code+'.clone()',element)if key.kind=='none'else emit_values(current,node,site.callback,Expression('('+key.code+').clone()',key.kind),[Expression(value.code+'.clone()',element)],[],score_kind)
        more,score=current.capture(score)
        held=current.fresh()
        better=current.comparison(ast.Gt()if largest else ast.Lt(),Expression(score.code+'.clone()',score_kind),Expression(held+'.0.clone()',score_kind),node)
        return (before+more+'let replace=match &'+best+'{Some('+held+')=>'+better+',None=>true};'
                +'if replace{'+best+'=Some(('+score.code+','+value.code+'));}')
    return ('let mut '+best+':Option<('+emitter.rust_type(score_kind)+','+emitter.rust_type(element)+')>=None;'+consume(append)
            +'class_list('+best+'.into_iter().map(|(_,value)|value).collect())')


def _bounded(emitter,node,site,source,key,element,score_kind,capacity,largest,consume,ordering,partial):
    from .native_classes import Expression
    from .native_aot_callables import emit_values
    heap,ordinal,initialized=(emitter.fresh()for _ in range(3))
    if isinstance(element,EmptyType):
        def impossible(current,item):return 'match '+item.code+'{};'
        if getattr(source.kind,'_native_class_generator',False):
            body='if '+capacity+'>0{'+consume(impossible)+'}'
        else:
            cursor=emitter.model.iterators.construct(emitter,node,source,kind=site.source)
            before,cursor=emitter.capture(cursor);pulled=emitter.model.iterators.pull(emitter,node,cursor);item=emitter.fresh()
            body=before+'if '+capacity+'>0{loop{let Some('+item+')=('+pulled.code+')else{break;};match '+item+'{}}}'
        return body+'class_list(Vec::<NativeEmpty>::new())'
    entry='('+emitter.rust_type(score_kind)+',usize,'+emitter.rust_type(element)+')'
    code='let mut '+heap+'=Vec::<'+entry+'>::new();let mut '+ordinal+':usize=0;let mut '+initialized+'=false;'
    heapify='heapify_cpython'if partial else'heapify'
    emitter.model.native_frame_heaps=getattr(emitter.model,'native_frame_heaps',set())|{'native_heapify','native_heapreplace','native_'+heapify}
    def decorated_less(a,b):
        from .native_float_identity import search_equal
        left=Expression(a+'.0.clone()',score_kind);right=Expression(b+'.0.clone()',score_kind)
        equal=search_equal(emitter,left,right,node)
        less=emitter.comparison(ast.Lt(),left,right,node)
        ordinal=a+'.1'+('>'if largest else'<')+b+'.1'
        return 'if '+equal+'{'+ordinal+'}else{'+less+'}'

    def compare_entries(a,b,*,finish=False):
        left,right=Expression(a+'.0.clone()',score_kind),Expression(b+'.0.clone()',score_kind)
        equal=emitter.comparison(ast.Eq(),left,right,node)
        primary=ordering(emitter,left,right,node)if finish or largest else ordering(emitter,right,left,node)
        tie=a+'.1.cmp(&'+b+'.1)'
        if finish:
            primary='('+primary+').map(|order:std::cmp::Ordering|order.reverse())'if largest else primary
            return 'if '+equal+'{Ok('+tie+')}else{'+primary+'}'
        # The root is the worst retained candidate; later equal candidates are worse.
        test='is_lt()'
        return 'if '+equal+'{Ok('+a+'.1>'+b+'.1)}else{('+primary+').map(|order:std::cmp::Ordering|order.'+test+')} '
    def operation(name,new_item=None):
        error=emitter.fresh();a,b=(emitter.fresh()for _ in range(2));result=emitter.fresh()
        if partial:
            comparison=decorated_less(a,b)if largest else decorated_less(b,a)
            attempt='(||->ClassResult<bool>{Ok('+comparison+')})()'
            error_type='NativeError'
            propagate='return Err(error)'
        else:
            attempt=compare_entries(a,b)
            error_type='String'
            propagate=emitter.at('Err::<(),String>(error)',node)
        closure=('|'+a+':&'+entry+','+b+':&'+entry+'|{if '+error+'.is_some(){return false;}'
                 +'let '+result+':Result<bool,'+error_type+'>='+attempt+';match '+result+'{Ok(value)=>value,Err(value)=>{'+error+'=Some(value);false}}}')
        args='&mut '+heap+(','+new_item if new_item is not None else'')+','+closure
        call='native_'+name+'('+args+')'
        if name=='heapreplace':call=emitter.at(call,node)
        return '{let mut '+error+':Option<'+error_type+'>=None;'+call+';if let Some(error)='+error+'{'+propagate+';}}'
    def append(current,item):
        if isinstance(item.kind,EmptyType):return 'match '+item.code+'{};'
        before,value=current.capture(Expression(current.coerce(item,element,node),element))
        score=Expression(value.code+'.clone()',element)if key.kind=='none'else emit_values(current,node,site.callback,Expression('('+key.code+').clone()',key.kind),[Expression(value.code+'.clone()',element)],[],score_kind)
        more,score=current.capture(score)
        entry_value='('+score.code+'.clone(),'+ordinal+','+value.code+')'
        top=Expression(heap+'[0].0.clone()',score_kind)
        first,second=(top,score)if largest else(score,top)
        if partial:improved=current.comparison(ast.Lt(),first,second,node)
        else:
            primary=ordering(current,first,second,node)
            improved=current.at('('+primary+').map(|order:std::cmp::Ordering|order.is_lt())',node)
        body=before+more+'if '+heap+'.len()<'+capacity+'{'+current.at(heap+'.try_reserve(1).map_err(|_|"MemoryError: cannot allocate selection heap".to_owned())',node)+';'+heap+'.push('+entry_value+');if '+heap+'.len()=='+capacity+'{'+operation(heapify)+initialized+'=true;}}else if '+improved+'{'+operation('heapreplace',entry_value)+'}'
        body+=ordinal+'='+current.at(ordinal+'.checked_add(1).ok_or_else(||"OverflowError: selection ordinal is too large".to_owned())',node)+';'
        return body
    # Constructing the source remains required when the count is zero; pulling does not.
    if getattr(source.kind,'_native_class_generator',False):loop='if '+capacity+'>0{'+consume(append)+'}'
    else:
        cursor=emitter.model.iterators.construct(emitter,node,source,kind=site.source);before,cursor=emitter.capture(cursor);pulled=emitter.model.iterators.pull(emitter,node,cursor);item=emitter.fresh()
        loop=before+'if '+capacity+'>0{loop{let Some('+item+')=('+pulled.code+')else{break;};'+append(emitter,Expression(item,pulled.kind))+'}}'
    code+=loop+'if !'+heap+'.is_empty()&&!'+initialized+'{'+operation(heapify)+'}'
    if partial:
        from .native_float_sorting import sort_indices
        reverse=str(largest).lower()
        code+=sort_indices(emitter,node,heap,reverse,lambda a,b:decorated_less(heap+'['+a+']',heap+'['+b+']'))
        return code+'class_list('+heap+'.into_iter().map(|(_,_,value)|value).collect())'
    a,b,error,result=(emitter.fresh()for _ in range(4));comparison=compare_entries(a,b,finish=True)
    code+='let mut '+error+':Option<String>=None;'+heap+'.sort_by(|'+a+','+b+'|{if '+error+'.is_some(){return std::cmp::Ordering::Equal;}let '+result+':Result<std::cmp::Ordering,String>='+comparison+';match '+result+'{Ok(value)=>value,Err(value)=>{'+error+'=Some(value);std::cmp::Ordering::Equal}}});if let Some(error)='+error+'{'+emitter.at('Err::<(),String>(error)',node)+';}class_list('+heap+'.into_iter().map(|(_,_,value)|value).collect())'
    return code
