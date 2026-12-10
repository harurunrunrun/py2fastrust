"""Typed Counter operations over shared insertion-ordered native mappings."""
import ast
from dataclasses import dataclass
from .native_types import alternatives,EmptyType


class CollectionsAdapter:
    from .native_user_containers import NAMES as USER_CONTAINERS
    NAMES=frozenset({'Counter','defaultdict','deque','OrderedDict','ChainMap','namedtuple'}) | USER_CONTAINERS
    TYPES=NAMES-{'namedtuple'}
    EAGER_ARGUMENTS={'Counter':frozenset({0}),'defaultdict':frozenset({1}),'deque':frozenset({0})}

    @staticmethod
    def eager_method_arguments(kind,name):
        if getattr(kind,'_native_class_deque',False)and name in {'extend','extendleft'}:return frozenset({0})
        if (getattr(kind,'_native_class_mapping',False)and kind.record.flavor=='Counter'
                and name in {'update','subtract'}):return frozenset({0})
        return None

    @staticmethod
    def match_type(emitter,node,value,name):
        from .native_classes import Expression
        from .native_unions import project,union_kind
        if union_kind(value.kind):
            return project(value.kind,value.code,lambda kind,text:CollectionsAdapter.match_type(emitter,node,Expression('('+text+').clone()',kind),name))
        if name in CollectionsAdapter.USER_CONTAINERS:
            from .native_user_containers import UserContainer
            return str(isinstance(value.kind,UserContainer) and value.kind.record.name==name).lower()
        if name=='deque':return str(getattr(value.kind,'_native_class_deque',False)).lower()
        if name=='ChainMap':
            from .native_chain_map import ChainMapType
            return str(isinstance(value.kind,ChainMapType)).lower()
        return str(name in CollectionsAdapter.TYPES and getattr(value.kind,'_native_class_mapping',False)and value.kind.record.flavor==name).lower()

    @staticmethod
    def analyze(model,plan,node,identity,normalized_call,positional,keywords,environment,*,factory):
        from .native_linked_members import MemberCall
        if identity.name in CollectionsAdapter.USER_CONTAINERS:
            from .native_user_containers import analyze_constructor
            return analyze_constructor(model,plan,node,identity.name,positional,keywords,environment,factory)
        if identity.name=='namedtuple':
            from .native_functional_named_tuple import analyze_factory
            return analyze_factory(model,plan,node,positional,keywords,environment,factory=factory,typed=False)
        if identity.name=='ChainMap':
            from .native_chain_map import analyze_constructor
            return analyze_constructor(model,plan,node,positional,keywords,factory)
        if identity.name=='OrderedDict':
            if len(positional)>1:
                return MemberCall(factory('none'),f'TypeError: expected at most 1 argument, got {len(positional)}')
            result=model.mappings.analyze_builtin(plan,node,'dict',positional,keywords,environment,factory,flavor='OrderedDict')
            return MemberCall(result)
        if identity.name=='deque':return MemberCall(model.deques.construct(plan,node,normalized_call,positional,keywords,environment,factory))
        if identity.name=='defaultdict':return MemberCall(model.mappings.defaultdicts.construct(plan,node,positional,keywords,environment,factory))
        return MemberCall(model.mappings.counters.construct(plan,node,positional,keywords,environment,factory))

    @staticmethod
    def emit(emitter,node,identity,record,positional,keywords):
        from .native_classes import shape
        if identity.name in CollectionsAdapter.USER_CONTAINERS:
            from .native_user_containers import emit_constructor
            return emit_constructor(emitter,node,identity.name,record,positional,keywords)
        if identity.name=='namedtuple':
            from .native_functional_named_tuple import emit_factory
            return emit_factory(emitter,node,record)
        if identity.name=='ChainMap':
            from .native_chain_map import emit_constructor
            return emit_constructor(emitter,node,record,positional)
        if identity.name=='OrderedDict':
            wanted=shape(record.result)
            if record.error:
                from .native_class_builtins import _error
                from .native import _string
                return _error(emitter,node,wanted,_string(record.error)+'.to_owned()')
            return emitter.model.mappings.emit_builtin(emitter,node,'dict',positional,dict(keywords),wanted)
        if identity.name=='deque':return emitter.model.deques.emit_constructor(emitter,node,positional,keywords,shape(record.result))
        if identity.name=='defaultdict':return emitter.model.mappings.defaultdicts.emit_constructor(emitter,node,positional,keywords,shape(record.result))
        return emitter.model.mappings.counters.emit_constructor(emitter,node,positional,keywords,shape(record.result))


@dataclass
class CounterSite:
    owner:object
    name:str
    source:object=None
    source_type:object=None
    mapping_source:bool=False
    error:str|None=None


@dataclass
class CounterUpdate:
    site:CounterSite
    result:object

    @property
    def error(self):return self.site.error


class Counters:
    def __init__(self,mappings):
        self.mappings=mappings;self.model=mappings.model;self.sites={};self.bound_mutations={}

    def validate(self,record,node):
        from .native_classes import shape,ClassUnsupported
        kind=shape(record.value)
        if record.flavor=='Counter' and not all(choice in COUNT_KINDS for choice in alternatives(kind)):
            raise ClassUnsupported(node,'this Counter needs a custom count protocol; typed counts must be builtin integers, booleans or floats',types=(('count',kind),),proof='typed Counter count operations')

    def construct(self,plan,node,arguments,keywords,environment,factory):
        from .native_classes import Cell
        from .native_types import EMPTY
        if len(arguments)>1:return factory(EMPTY)
        record=self.mappings.record(plan,node,'dict','Counter',flavor='Counter')
        self.model.contribute(record.value,Cell('int'),node)
        site=CounterSite(Cell(record.kind),'construct');self.sites[(plan.index,id(node))]=site
        if arguments:self._source(plan,node,site,arguments[0],environment)
        record.source=site.source;record.source_type=site.source_type
        self._keywords(record,keywords,node)
        return factory(record.kind)

    def _keywords(self,record,keywords,node):
        from .native_classes import Cell
        for name,value in keywords:
            self.mappings.contribute_key(record,Cell('str'),node)
            self.model.contribute(record.value,value,node)

    def _source(self,plan,node,site,source,environment):
        from .native_classes import Cell,shape,ClassUnsupported
        from .native_class_mappings import mapping_kind
        from .native_mapping_proxy import backing_cell
        source=backing_cell(self.model,source,node)
        site.source=source;kinds=alternatives(shape(source))
        owners=alternatives(shape(site.owner))
        if getattr(shape(source),'_native_class_generator',False):
            item=self.model.generators.demand(plan,node,source,environment)
            for owner in owners:self.mappings.contribute_key(owner.record,item,node)
            return
        ordinary=[]
        for kind in kinds:
            if kind=='none':continue
            if mapping_kind(kind)and kind.record.category=='dict':
                for owner in owners:
                    self.mappings.contribute_key(owner.record,kind.record.key,node)
                    self.model.contribute(owner.record.value,kind.record.value,node)
            else:ordinary.append(kind)
        site.mapping_source=bool(kinds)and not ordinary
        if ordinary or not kinds:
            site.source_type=self.model.iterators.source(plan,node,source,environment=environment)
            item=self.model.iterators.demand(plan,node,Cell(site.source_type),environment)
            for owner in owners:self.mappings.contribute_key(owner.record,item,node)

    def analyze_mutation(self,plan,node,receiver,name,arguments,keywords,environment,*,identity=None):
        from .native_classes import shape,ClassUnsupported
        from .native_types import EMPTY
        site=CounterSite(receiver,name)
        if len(arguments)>1:
            site.error=_binding_error(name,len(arguments),[key for key,_ in keywords])
            if site.error is None:
                raise ClassUnsupported(node,'this Counter mutation accepts at most one positional iterable',
                                       proof='Counter mutation argument binding')
            return CounterUpdate(site,self.model.cell(plan,node,EMPTY,identity=identity))
        if arguments:self._source(plan,node,site,arguments[0],environment)
        for kind in alternatives(shape(receiver)):self._keywords(kind.record,keywords,node)
        return CounterUpdate(site,self.model.cell(plan,node,'none',identity=identity))

    def analyze_method(self,plan,node,receiver,arguments,keywords,environment):
        from .native_classes import Cell,shape,ClassUnsupported
        from .native_class_mappings import mapping_kind
        kinds=alternatives(shape(receiver));name=node.func.attr
        if not kinds or not all(mapping_kind(kind)and kind.record.flavor=='Counter'for kind in kinds):return None
        if name=='elements':
            from .native_counter_elements import analyze as analyze_elements
            result=analyze_elements(self.model,plan,node,receiver,arguments,keywords)
            self.sites[(plan.index,id(node))]=CounterSite(receiver,name)
            return result
        if name not in {'update','subtract','total','most_common'}:return None
        if name in {'update','subtract'}:
            mutation=self.analyze_mutation(plan,node,receiver,name,arguments,keywords,environment)
            self.sites[(plan.index,id(node))]=mutation.site
            return mutation.result
        invalid=(name=='total'and(arguments or keywords)
                 or name=='most_common'and(len(arguments)>1 or any(key!='n'for key,value in keywords)or arguments and keywords))
        if invalid:
            message=_binding_error(name,len(arguments),[key for key,value in keywords])
            if message is not None:
                from .native_types import EMPTY
                site=CounterSite(receiver,name);site.error=message
                self.sites[(plan.index,id(node))]=site
                return self.model.cell(plan,node,EMPTY)
        if name=='total':
            if arguments or keywords:raise ClassUnsupported(node,'Counter.total takes no arguments; this method binding is not represented',proof='Counter.total argument binding')
            site=CounterSite(receiver,name);result=self.model.cell(plan,node,'int')
            if any('float' in alternatives(shape(kind.record.value)) for kind in kinds):
                self.model.contribute(result,Cell('float'),node)
        else:
            if len(arguments)>1 or any(key!='n'for key,value in keywords)or arguments and keywords:
                raise ClassUnsupported(node,'Counter.most_common accepts one optional n argument; these supplied bindings are incompatible',proof='Counter.most_common argument binding')
            limit=arguments[0]if arguments else keywords[0][1]if keywords else Cell('none')
            limit_kind=shape(limit)
            if limit_kind is not None and any(kind not in {'int','bool','int_bool','float','none'}for kind in alternatives(limit_kind)):
                raise ClassUnsupported(node,'Counter.most_common n requires a builtin integer, float or None; custom index conversion is not implemented',types=(('n',limit_kind),),proof='Counter.most_common index conversion')
            site=CounterSite(receiver,name)
            result=self.model.cell(plan,node,'list',(Cell('tuple',(Cell(),Cell())),))
            key,value=result.root().args[0].root().args
            for kind in kinds:
                self.model.contribute(key,kind.record.key,node);self.model.contribute(value,kind.record.value,node)
        self.sites[(plan.index,id(node))]=site
        return result

    def emit_method(self,emitter,node):
        from .native_classes import Expression
        from .call_semantics import normalize_call
        from .native_unions import project,union_kind
        site=self.sites.get((emitter.plan.index,id(node)))
        if site is None or site.name=='construct':return None
        before,owner=emitter.capture(emitter.expression(node.func.value));arguments=[];keywords=[]
        for argument in normalize_call(node).evaluation_order:
            setup,value=emitter.capture(emitter.expression(argument.expression));before+=setup
            if argument.name is None:arguments.append(value)
            else:keywords.append((argument.name,value))
        wanted=emitter.kind(node)
        if getattr(site,'error',None):
            from .native import _string
            return Expression('{'+before+emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+_string(site.error)+'.to_owned())',node)+'}',wanted)
        if site.name=='elements':
            from .native_counter_elements import emit as emit_elements
            return Expression('{'+before+emit_elements(emitter,node,owner).code+'}',wanted)
        def branch(kind,text):
            captured,value=emitter.capture(Expression('('+text+').clone()',kind))
            return '{'+captured+self._emit_method(emitter,node,site,value,arguments,keywords,wanted)+'}'
        code=project(owner.kind,owner.code,branch)if union_kind(owner.kind)else branch(owner.kind,owner.code)
        return Expression('{'+before+code+'}',wanted)

    def _emit_method(self,emitter,node,site,owner,arguments,keywords,wanted):
        from .native_classes import Expression,shape
        from .native_types import TupleType
        if site.name in {'update','subtract'}:
            code=self._consume(emitter,node,owner,arguments[0],site,subtract=site.name=='subtract')if arguments else''
            if keywords:
                from .native import _string
                empty=emitter.fresh();code+='let '+empty+'='+owner.code+'.borrow().is_empty();'
                if site.name=='update'and self.mappings.views.positions_enabled():
                    code+='if '+empty+'{'+emitter.at(owner.code+'.borrow_mut().prepare_keywords('+str(len(keywords))+')',node)+';}'
                for key,amount in keywords:
                    code+=self._add(emitter,node,owner,Expression('NativeText::from('+_string(key)+')','str'),amount,subtract=site.name=='subtract',replace_if_empty=empty if site.name=='update'else None)
            # With nothing to add the block is just the unit value (a bare {()} block warns).
            return '{'+code+'()}'if code else'()'
        record=owner.kind.record
        if site.name=='total':
            return self._total(emitter,node,owner,wanted)
        limit=arguments[0]if arguments else keywords[0][1]if keywords else Expression('()','none')
        from .native_unions import project,union_kind
        def rows_for(kind,text):
            rows,read,left,right=(emitter.fresh()for _ in range(4))
            count_kind=shape(record.value)
            checked=_ordered_counts(emitter,node,read,count_kind)
            def compare(a,b):
                return _count_order(emitter,node,count_kind,Expression(a,count_kind),Expression(b,count_kind))
            if kind=='none':
                comparison=compare(left+'.1',right+'.1')
                return ('{let '+read+'='+owner.code+'.borrow();'+checked
                        +'let mut '+rows+'='+read+'.entries.iter().cloned().collect::<Vec<_>>();'
                        +rows+'.sort_by(|'+left+','+right+'|'+comparison+');'+rows+'}')
            size,value,count=(emitter.fresh()for _ in range(3))
            comparison=compare('(*'+left+')','(*'+right+')')
            selected=emitter.at('class_counter_best(&'+read+'.entries,'+count+',|'+left+','+right+'|'+comparison+')',node)
            if checked:
                selected='{if '+count+'>0{'+checked+'}'+selected+'}'
            if kind=='float':
                from .native_float_identity import raw
                limit = raw(emitter, Expression(text, kind)).code
                # nlargest checks n == 1 before comparing with len(items).
                # For nonnegative floats, truncation preserves n >= an integer size.
                large = f'{value}>=0.0_f64&&({value} as usize)>={size}'
                failure = emitter.at(f'Err::<usize,String>((if {large}{{"TypeError: slice indices must be integers or None or have an __index__ method"}}'
                                     'else{"TypeError: \'float\' object cannot be interpreted as an integer"}).to_owned())',node)
                count_check = f'if {value}==1.0_f64{{{size}.min(1)}}else{{{failure}}}'
                return f'{{let {value}={limit};let {read}={owner.code}.borrow();let {size}={read}.len();let {count}={count_check};{selected}}}'
            number=emitter.number(Expression('('+text+').clone()',kind))
            offset=emitter.at('class_index(&'+value+','+size+')',node)
            return '{let '+value+'='+number+';let '+size+'='+owner.code+'.borrow().len();let '+count+'=if '+value+'<='+emitter.literal(0)+'{0}else if '+value+'>=class_from_usize('+size+'){'+size+'}else{'+offset+'};let '+read+'='+owner.code+'.borrow();'+selected+'}'
        code=project(limit.kind,limit.code,rows_for)if union_kind(limit.kind)else rows_for(limit.kind,limit.code)
        item=emitter.fresh();old=TupleType((shape(record.key),shape(record.value)))
        converted=emitter.coerce(Expression(item,old),wanted.element,node)
        return 'class_list(('+code+').into_iter().map(|'+item+'|'+converted+').collect::<Vec<_>>())'

    def _total(self,emitter,node,owner,wanted):
        from .native_classes import Expression,shape
        from .native_primitive_ops import emit
        accumulator,read,item=(emitter.fresh()for _ in range(3))
        kind=shape(owner.kind.record.value)
        zero=Expression(emitter.literal(0),'int',0)
        if 'float' in alternatives(kind):
            from .native_float_sum import emit as float_sum
            start=emitter.coerce(zero,wanted,node)
            setup,action,finish=float_sum(emitter,node,zero,kind,wanted,item,accumulator)
            total=accumulator
        else:
            start=zero.code
            result=emit(emitter,ast.Add(),Expression(accumulator+'.clone()','int'),Expression(item+'.clone()',kind),node,'int')
            setup=finish=''
            action=accumulator+'='+result.code+';'
            total=emitter.coerce(Expression(accumulator,'int'),wanted,node)
        return ('{let mut '+accumulator+'='+start+';'+setup+'let '+read+'='+owner.code+'.borrow();'
                +'for(_,'+item+')in '+read+'.entries.iter(){'+action+'}'+finish+total+'}')

    def _add(self,emitter,node,owner,key,amount,*,subtract=False,replace_if_empty=None):
        from .native_classes import Expression,shape
        from .native_primitive_ops import emit
        record=owner.kind.record
        current=emitter.fresh();prior=self.mappings.emit_get(emitter,node,owner,key,shape(record.value)).code
        old=Expression(current,shape(record.value));wanted=shape(record.value)
        value=emit(emitter,ast.Sub()if subtract else ast.Add(),old,amount,node,wanted)
        updated='let '+current+'='+prior+';'+self.mappings._set(emitter,node,owner,key,value)
        if replace_if_empty is not None:
            updated='if '+replace_if_empty+'{'+self.mappings._set(emitter,node,owner,key,amount)+'}else{'+updated+'}'
        return updated

    def _consume(self,emitter,node,owner,source,site,*,subtract=False):
        from .native_classes import Expression,shape
        from .native_unions import project,union_kind
        from .native_mapping_proxy import backing
        source=backing(emitter,source,node)
        if source.kind=='none':return ''
        if getattr(source.kind,'_native_class_generator',False):
            def append(current,item):
                return self._add(current,node,owner,item,Expression(current.literal(1),'int',1),subtract=subtract)
            return self.model.generators.consume(emitter,node,'eager_member',source,[source],{},'none',append_item=append).code+';'
        if union_kind(source.kind):
            from .native_class_mappings import mapping_kind
            def branch(kind,text):
                nested=CounterSite(site.owner,site.name,site.source,site.source_type,mapping_kind(kind)and kind.record.category=='dict')
                code=self._consume(emitter,node,owner,Expression('('+text+').clone()',kind),nested,subtract=subtract)
                return '{'+code+'}'
            return project(source.kind,source.code,branch)+';'
        if site.mapping_source:
            empty=emitter.fresh()if not subtract else None
            code='let '+empty+'='+owner.code+'.borrow().is_empty();'if empty else''
            def branch(kind,text):
                self.mappings.views.require_positions(kind,node)
                cursor,item,key,value=(emitter.fresh()for _ in range(4))
                key_kind=shape(kind.record.key);value_kind=shape(kind.record.value)
                pull=emitter.at(cursor+'.next(|key,value|(key.clone(),value.clone()))',node)
                seed=''
                if empty and self.mappings.views.positions_enabled():
                    info=emitter.fresh();seed='if '+empty+'{let '+info+'={('+text+').borrow().entries.mapping_seed()};'+emitter.at(owner.code+'.borrow_mut().prepare_mapping_info('+info+')',node)+';}'
                body=seed+'let mut '+cursor+'=ClassMappingCursor::new(('+text+').clone());loop{let Some('+item+')=('+pull+')else{break;};let ('+key+','+value+')='+item+';'
                body+=self._add(emitter,node,owner,Expression(key,key_kind),Expression(value,value_kind),subtract=subtract,replace_if_empty=None if subtract else empty)
                return '{'+body+'}}'
            return code+(project(source.kind,source.code,branch)if union_kind(source.kind)else branch(source.kind,source.code))+';'
        from .native_class_iterators import iterator_kind
        if iterator_kind(source.kind):before,iterator='',source
        else:before,iterator=emitter.capture(self.model.iterators.construct(emitter,node,source,kind=site.source_type))
        pulled=self.model.iterators.pull(emitter,node,iterator);key=emitter.fresh()
        body=self._add(emitter,node,owner,Expression(key,pulled.kind),Expression(emitter.literal(1),'int',1),subtract=subtract)
        return before+'loop{let Some('+key+')=('+pulled.code+')else{break;};'+body+'}'

    def emit_constructor(self,emitter,node,arguments,keywords,wanted):
        from .native_classes import Expression
        if len(arguments)>1:
            from .native import _string
            from .native_class_builtins import _error
            message = f'TypeError: Counter.__init__() takes from 1 to 2 positional arguments but {len(arguments)+1} were given'
            return _error(emitter,node,wanted,_string(message)+'.to_owned()')
        site=self.sites[(emitter.plan.index,id(node))];record=wanted.record;record.emitted=True
        owner=emitter.fresh();value=Expression(owner,wanted);code='let '+owner+'='+self.mappings._new(emitter,record)+';'
        if arguments:code+=self._consume(emitter,node,value,arguments[0],site)
        if keywords:
            from .native import _string
            empty=emitter.fresh();code+='let '+empty+'='+owner+'.borrow().is_empty();'
            if self.mappings.views.positions_enabled():
                code+='if '+empty+'{'+emitter.at(owner+'.borrow_mut().prepare_keywords('+str(len(keywords))+')',node)+';}'
            for key,amount in keywords:
                code+=self._add(emitter,node,value,Expression('NativeText::from('+_string(key)+')','str'),amount,replace_if_empty=empty)
        return Expression('{'+code+owner+'}',wanted)

    def show(self,emitter,value,node):
        from .native_classes import Expression,shape
        record=value.kind.record;owner,read,rows,left,right,key,item=(emitter.fresh()for _ in range(7))
        kind=shape(record.value)
        compare=_count_order(emitter,node,kind,Expression(left+'.1',kind),Expression(right+'.1',kind))
        checked=_ordered_counts(emitter,node,read,kind)
        k=emitter.show(Expression(key+'.clone()',shape(record.key)),node,True)
        v=emitter.show(Expression(item+'.clone()',kind),node,True)
        return ('{let '+owner+'=('+value.code+').clone();let '+read+'='+owner+'.borrow();'+checked
                +'let mut '+rows+'='+read+'.entries.iter().collect::<Vec<_>>();'
                +rows+'.sort_by(|'+left+','+right+'|'+compare+');if '+rows+'.is_empty(){"Counter()".to_owned()}'
                +'else{format!("Counter({{{}}})",'+rows+'.into_iter().map(|('+key+','+item+')|'
                +'format!("{}: {}",'+k+','+v+')).collect::<Vec<_>>().join(", "))}}')


    def runtime(self):
        return COUNTER_HEAP if any(record.flavor=='Counter'for record in self.mappings.records)else''


COUNT_KINDS = frozenset({'int', 'bool', 'int_bool', 'float'})


def _count_order(emitter,node,kind,left,right):
    """Descending Python numeric order, including exact mixed comparisons."""
    from .native_classes import Expression
    if kind in {'int','bool'}:
        return '('+right.code+').cmp(&('+left.code+'))'
    if 'float' not in alternatives(kind):
        a=emitter.number(Expression(right.code+'.clone()',kind))
        b=emitter.number(Expression(left.code+'.clone()',kind))
        return '('+a+').cmp(&('+b+'))'
    a=Expression('('+left.code+').clone()',kind)
    b=Expression('('+right.code+').clone()',kind)
    greater=emitter.comparison(ast.Gt(),a,b,node)
    smaller=emitter.comparison(ast.Lt(),a,b,node)
    return (f'if {greater}{{std::cmp::Ordering::Less}}else if {smaller}{{std::cmp::Ordering::Greater}}'
            'else{std::cmp::Ordering::Equal}')


def _ordered_counts(emitter,node,read,kind):
    from .native_classes import Expression
    from .native_float_identity import raw
    from .native_unions import project,union_kind
    if 'float' not in alternatives(kind):
        return ''
    count=emitter.fresh()
    def is_nan(choice,code):
        return '('+raw(emitter,Expression(code,choice)).code+').is_nan()' if choice=='float' else 'false'
    check=project(kind,'(*'+count+')',is_nan) if union_kind(kind) else is_nan(kind,'(*'+count+')')
    error=emitter.at('Err::<(),String>("NotImplementedError: ordering Counter counts containing NaN is unsupported".to_owned())',node)
    return f'if {read}.len()>1&&{read}.entries.iter().any(|(_,{count})|{check}){{{error};}}'


COUNTER_HEAP=r'''
struct ClassCounterRank<'a,K,V,F>{item:&'a(K,V),order:usize,compare:&'a F}
impl<K,V,F:Fn(&V,&V)->std::cmp::Ordering> PartialEq for ClassCounterRank<'_,K,V,F>{
    fn eq(&self,other:&Self)->bool{self.cmp(other)==std::cmp::Ordering::Equal}
}
impl<K,V,F:Fn(&V,&V)->std::cmp::Ordering> Eq for ClassCounterRank<'_,K,V,F>{}
impl<K,V,F:Fn(&V,&V)->std::cmp::Ordering> PartialOrd for ClassCounterRank<'_,K,V,F>{
    fn partial_cmp(&self,other:&Self)->Option<std::cmp::Ordering>{Some(self.cmp(other))}
}
impl<K,V,F:Fn(&V,&V)->std::cmp::Ordering> Ord for ClassCounterRank<'_,K,V,F>{
    fn cmp(&self,other:&Self)->std::cmp::Ordering{
        (self.compare)(&self.item.1,&other.item.1).then_with(||self.order.cmp(&other.order))
    }
}
fn class_counter_best<K:Clone,V:Clone,F:Fn(&V,&V)->std::cmp::Ordering>(
    entries:&NativeDictionaryEntries<(K,V)>,count:usize,compare:F
)->Result<Vec<(K,V)>,String>{
    if count==0{return Ok(Vec::new());}
    let mut heap=std::collections::BinaryHeap::new();
    heap.try_reserve(count).map_err(|_|"MemoryError: cannot allocate Counter selection".to_owned())?;
    for(order,item)in entries.iter().enumerate(){
        let candidate=ClassCounterRank{item,order,compare:&compare};
        if heap.len()<count{heap.push(candidate);}
        else if candidate<*heap.peek().unwrap(){*heap.peek_mut().unwrap()=candidate;}
    }
    let mut selected=heap.into_vec();
    selected.sort_unstable();
    let mut result=Vec::new();
    result.try_reserve(selected.len()).map_err(|_|"MemoryError: cannot allocate Counter result".to_owned())?;
    for item in selected{result.push(item.item.clone());}Ok(result)
}
'''


def _binding_error(name,count,names):
    """The converting CPython's binding TypeError for this Counter method call shape (Lib/collections), or None."""
    import collections
    try:
        getattr(collections.Counter(),name)(*([None]*count),**{key:None for key in names})
    except TypeError as error:
        return 'TypeError: '+str(error)
    except Exception:
        return None
    return None
