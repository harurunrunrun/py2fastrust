"""Registered shared builtin deque handles for independently typed frames."""
import ast
from dataclasses import dataclass,field
from .call_semantics import FunctionSignature,CallBindingError,normalize_call
from .native_types import EMPTY,alternatives

CONSTRUCTOR=FunctionSignature.declaration(('iterable','maxlen'),default_names=('iterable','maxlen'))
METHODS={'append':('value',),'appendleft':('value',),'pop':(),'popleft':(),'clear':(),'copy':(),'extend':('iterable',),'extendleft':('iterable',),'reverse':(),'rotate':('n',),'count':('value',),'index':('value','start','stop'),'remove':('value',),'insert':('i','x')}

@dataclass(frozen=True)
class DequeType:
    index:int
    record:object=field(compare=False,hash=False,repr=False)
    _native_reference_cloneable=True
    _native_class_deque=True
    @property
    def _native_kind_tag(self):return 'class_deque_'+str(self.index)
    @property
    def element(self):
        from .native_classes import shape
        return shape(self.record.element)
    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return (shape(self.record.element),)

@dataclass
class DequeRecord:
    index:int
    node:object
    plan:object
    element:object
    emitted:bool=False
    @property
    def kind(self):return DequeType(self.index,self)

@dataclass
class DequeSite:
    owner:object
    name:str
    binding:object=None
    source_type:object=None
    rich_searches:set=field(default_factory=set)

class Deques:
    def __init__(self,model):
        self.model=model;self.records=[];self.allocations={};self.sites={}
        from .native_class_deque_indexing import Indexes
        self.indexes=Indexes(self)
    def owns(self,kind):return isinstance(kind,DequeType)and kind.index<len(self.records)and self.records[kind.index]is kind.record
    def snapshot(self):
        from .native_classes import shape
        return tuple(shape(record.element)for record in self.records)
    def default_uninhabited(self):
        from .native_classes import Cell,merge
        for record in self.records:
            if record.element.root().tag is None:merge(record.element,Cell(EMPTY),record.node)
    def validate(self,kind,node,seen):
        from .native_classes import ClassUnsupported
        from .native_class_storage import validate
        marker=('deque',kind.index)
        if not self.owns(kind):raise ClassUnsupported(node,'this deque handle has no registered allocation family',proof='registered deque ownership')
        if marker in seen:raise ClassUnsupported(node,'these deque elements permit a recursive shared ownership layout; cycle-aware deque storage is not implemented',proof='finite deque element layout and cycle-aware lifetime')
        validate(kind.record.element,node,self.model.integer,seen=seen|{marker},model=self.model)
    def add_lifetime_edges(self,edges,targets):
        for record in self.records:
            edges[('deque',record.index)]={target for child in record.kind._native_owned_kinds if child is not None for target in targets(child)}
    def _contribute(self,target,value,node):
        if not self.model.namespace.contribute(target,value,node,force=True):self.model.contribute(target,value,node)
    def element(self,kind):return kind.record.element if isinstance(kind,DequeType)else None
    def _binding(self,node,signature,metadata):
        from .native_classes import ClassUnsupported
        try:return signature.plan(metadata)
        except CallBindingError as error:raise ClassUnsupported(node,'this deque call needs its C-API signature-error transport: '+str(error),proof='deque captured call binding')from None
    def _validate_maxlen(self,node,value):
        from .native_classes import ClassUnsupported,InstanceType,domain,shape
        from .native_instance_calls import defines_slot
        builtins={'int','bool','int_bool','none','float','str','bytes','list','tuple','tuple_sequence','range','function'}
        for kind in alternatives(shape(value)):
            if kind is None or domain(kind) in builtins:
                continue
            if isinstance(kind,InstanceType) and not defines_slot(self.model,kind,'__index__'):
                continue
            raise ClassUnsupported(node,'deque maxlen needs this value\'s __index__ protocol; that index conversion adapter is not implemented',types=(('maxlen',kind),),proof='deque maximum length index conversion')
    def construct(self,plan,node,metadata,arguments,keywords,environment,factory):
        from .native_classes import Cell,shape
        key=plan.index,id(node)
        if key not in self.allocations:
            record=DequeRecord(len(self.records),node,plan,Cell());self.allocations[key]=record;self.records.append(record)
        record=self.allocations[key];binding=self._binding(node,CONSTRUCTOR,metadata)
        values=iter(arguments+[value for _,value in keywords])
        bound=binding.capture(lambda expression,parameter:next(values),defaults={'iterable':None,'maxlen':Cell('none')}).by_name
        self._validate_maxlen(node,bound['maxlen'])
        site=DequeSite(Cell(record.kind),'construct',binding)
        source=bound['iterable']
        if source is not None:
            if getattr(shape(source),'_native_class_generator',False):item=self.model.generators.demand(plan,node,source,environment)
            else:
                site.source_type=self.model.iterators.source(plan,node,source,environment=environment)
                item=self.model.iterators.demand(plan,node,Cell(site.source_type),environment)
            self._contribute(record.element,item,node)
        self.sites[key]=site
        return factory(record.kind)
    def analyze_attribute(self,plan,node,receiver):
        from .native_classes import Cell,shape,ClassUnsupported
        kinds=alternatives(shape(receiver))
        if not kinds or not all(isinstance(kind,DequeType)for kind in kinds):return None
        from .native_deque_bound_methods import NAMES,acquire
        if node.attr in NAMES:return acquire(self.model,plan,node,kinds)
        if node.attr!='maxlen':raise ClassUnsupported(node,'deque attribute '+repr(node.attr)+' needs a bound builtin method or deque-specific attribute adapter; only direct supported method calls and readonly maxlen are implemented',proof='stored deque attribute/method protocol')
        return self.model.cell(plan,node,'union',(Cell('int'),Cell('none')))
    def analyze_method(self,plan,node,receiver,arguments,keywords,environment):
        from .native_classes import Cell,shape,ClassUnsupported
        kinds=alternatives(shape(receiver))
        if not kinds or not all(isinstance(kind,DequeType)for kind in kinds):return None
        name=node.func.attr
        if name not in METHODS and name!='__init__':raise ClassUnsupported(node,'deque.'+name+' needs its shared deque operation/cursor adapter; this typed frame slice implements append, appendleft, pop, popleft, clear, copy, extend, extendleft, reverse, rotate, count, index, remove and insert',proof='registered deque method protocol')
        if name=='__init__':
            # deque_init on an existing deque: new maxlen, cleared contents, then extend.
            binding=self._binding(node,CONSTRUCTOR,normalize_call(node))
            site=DequeSite(receiver,name,binding)
            values=iter(arguments+[value for _,value in keywords])
            bound=binding.capture(lambda expression,parameter:next(values),defaults={'iterable':None,'maxlen':Cell('none')}).by_name
            self._validate_maxlen(node,bound['maxlen'])
            if bound['iterable']is not None:
                source=bound['iterable']
                site.source_type=self.model.iterators.source(plan,node,source,environment=environment)
                item=self.model.iterators.demand(plan,node,Cell(site.source_type),environment)
                for kind in kinds:self._contribute(kind.record.element,item,node)
            self.sites[(plan.index,id(node))]=site
            return self.model.cell(plan,node,'none')
        parameters=METHODS[name]
        defaults={'rotate':('n',),'index':('start','stop')}.get(name,())
        binding=self._binding(node,FunctionSignature.declaration(parameters,positional_only=parameters,default_names=defaults),normalize_call(node))
        site=DequeSite(receiver,name,binding)
        if name in {'extend','extendleft'}:
            source=arguments[0]
            if getattr(shape(source),'_native_class_generator',False):item=self.model.generators.demand(plan,node,source,environment)
            else:
                site.source_type=self.model.iterators.source(plan,node,source,environment=environment)
                item=self.model.iterators.demand(plan,node,Cell(site.source_type),environment)
            for kind in kinds:self._contribute(kind.record.element,item,node)
            result=self.model.cell(plan,node,'none')
        elif name=='rotate':
            if arguments:self.indexes._index(node,arguments[0])
            result=self.model.cell(plan,node,'none')
        elif name in {'append','appendleft'}:
            for kind in kinds:self._contribute(kind.record.element,arguments[0],node)
            result=self.model.cell(plan,node,'none')
        elif name in {'pop','popleft'}:
            result=self.model.cell(plan,node)
            for kind in kinds:self._contribute(result,kind.record.element,node)
        elif name=='copy':result=self.model.cell(plan,node);self._contribute(result,receiver,node)
        elif name in {'count','index','remove'}:
            # deque_count/deque_index/deque_remove compare items with ==; a
            # user __eq__ could mutate the deque during the scan.
            from .native_classes import domain
            from .native_deque_rich_search import analyze as analyze_rich_search
            rich=set()
            for kind in kinds:
                if analyze_rich_search(self.model,plan,node,kind,arguments[0],environment):
                    rich.add(kind)
                    continue
                element=shape(kind.record.element)
                if element is not None and any(domain(choice)=='object'for choice in alternatives(element)):
                    raise ClassUnsupported(node,'deque.'+name+' over source instances needs __eq__ dispatch with the deque mutation check; builtin element values are implemented',types=(('element',element),),proof='deque search equality protocol')
            site.rich_searches=rich
            # Sequence searches compare with the identity shortcut (a reused NaN matches itself).
            from .native_float_identity import require
            for kind in kinds:require(self.model,plan,node,('scalar_identity','deque_'+name),kind.record.element,arguments[0])
            result=self.model.cell(plan,node,'int'if name!='remove'else'none')
        elif name=='insert':
            self.indexes._index(node,arguments[0])
            for kind in kinds:self._contribute(kind.record.element,arguments[1],node)
            result=self.model.cell(plan,node,'none')
        else:result=self.model.cell(plan,node,'none')
        self.sites[(plan.index,id(node))]=site
        return result
    def rust_type(self,emitter,kind):
        from .native_classes import shape
        return 'Rc<RefCell<ClassDeque<'+emitter.rust_type(shape(kind.record.element))+'>>>'
    def truth(self,emitter,value):return '!('+value.code+').borrow().is_empty()'
    def show(self,emitter,value,node):
        from .native_classes import Expression,shape
        owner,item,result=emitter.fresh(),emitter.fresh(),emitter.fresh()
        text=emitter.show(Expression(item+'.clone()',shape(value.kind.record.element)),node,True)
        return '{let '+owner+'=('+value.code+').clone();let '+result+'=native_deque_repr_with(&'+owner+'.borrow(),|'+item+'|'+text+');'+result+'}'
    def emit_attribute(self,emitter,node,value,wanted):
        from .native_classes import Expression
        from .native_unions import project,construct
        def leaf(kind,text):
            code='('+text+').borrow().maxlen'
            return code+'.map(|value|class_from_usize(value))'
        return Expression(project(value.kind,value.code,leaf),wanted)
    def _maxlen(self,emitter,node,value):
        from .native_classes import Expression
        from .native_unions import project
        from .native import _string
        def leaf(kind,text):
            if kind=='none':return 'None'
            if kind not in {'int','bool','int_bool'}:return emitter.at('Err::<Option<usize>,String>("TypeError: an integer is required".to_owned())',node)
            number=emitter.number(Expression('('+text+').clone()',kind))
            wide='('+number+').to_i128()'if self.model.integer=='bigint'else'Some(('+number+')as i128)'
            size=emitter.at('('+wide+').and_then(|value|isize::try_from(value).ok()).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())',node)
            return 'Some('+emitter.at('native_deque_maxlen('+size+')',node)+')'
        return project(value.kind,value.code,leaf)
    def _rotation(self,emitter,node,value):
        from .native_classes import Expression
        from .native_unions import project
        from .native_class_builtins import _type_name
        def leaf(kind,text):
            argument=Expression('('+text+').clone()',kind)
            if kind not in {'int','bool','int_bool'}:
                return emitter.at('Err::<isize,String>(format!("TypeError: \'{}\' object cannot be interpreted as an integer",'+_type_name(emitter,argument,node)+'))',node)
            number=emitter.number(argument)
            wide='('+number+').to_i128()'if self.model.integer=='bigint'else'Some(('+number+')as i128)'
            return emitter.at('('+wide+').and_then(|value|isize::try_from(value).ok()).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())',node)
        return project(value.kind,value.code,leaf)
    def _consume(self,emitter,node,owner,source,site,*,left=False,extending=False,check_identity=True):
        from .native_classes import Expression,shape
        def append(current,item):
            value=current.coerce(item,shape(owner.kind.record.element),node)
            push=current.at('('+owner.code+').borrow_mut().push_'+('front'if left else'back')+'('+value+')',node)+';'
            return 'if ('+owner.code+').borrow().maxlen!=Some(0){'+push+'}'if extending else push
        if getattr(source.kind,'_native_class_generator',False):
            return self.model.generators.consume(emitter,node,'eager_member',source,[source],{},'none',append_item=append).code+';'
        from .native_unions import project,union_kind
        if extending and union_kind(source.kind):
            return project(source.kind,source.code,lambda kind,text:'{'+self._consume(emitter,node,owner,Expression('('+text+').clone()',kind),site,left=left,extending=True)+'}')+';'
        if extending and check_identity and getattr(source.kind,'_native_class_deque',False)and self.rust_type(emitter,source.kind)==self.rust_type(emitter,owner.kind):
            copy,item=emitter.fresh(),emitter.fresh()
            copied=emitter.at('native_deque_mapped_copy(&('+source.code+').borrow(),|value|value.clone())',node)
            snapshot='{let '+copy+'='+copied+';for '+item+' in '+copy+'.values{'+append(emitter,Expression(item,source.kind.element))+'}}'
            live=self._consume(emitter,node,owner,source,site,left=left,extending=True,check_identity=False)
            return 'if Rc::ptr_eq(&('+owner.code+'),&('+source.code+'))'+snapshot+'else{'+live+'}'
        from .native_class_iterators import iterator_kind
        if iterator_kind(source.kind):before,iterator='',source
        else:before,iterator=emitter.capture(self.model.iterators.construct(emitter,node,source,kind=site.source_type))
        pulled=self.model.iterators.pull(emitter,node,iterator);item=emitter.fresh()
        return before+'loop{let Some('+item+')=('+pulled.code+')else{break;};'+append(emitter,Expression(item,pulled.kind))+'}'
    def emit_constructor(self,emitter,node,arguments,keywords,wanted):
        from .native_classes import Expression,shape
        site=self.sites[(emitter.plan.index,id(node))];record=wanted.record;record.emitted=True
        values=iter(arguments+[value for _,value in keywords])
        bound=site.binding.capture(lambda expression,parameter:next(values),defaults={'iterable':None,'maxlen':Expression('()','none')}).by_name
        owner=emitter.fresh();code='let '+owner+'=Rc::new(RefCell::new(ClassDeque::<'+emitter.rust_type(shape(record.element))+'>::new('+self._maxlen(emitter,node,bound['maxlen'])+')));'
        if bound['iterable']is not None:code+=self._consume(emitter,node,Expression(owner,wanted),bound['iterable'],site)
        return Expression('{'+code+owner+'}',wanted)
    def emit_end_operation(self,emitter,node,owner,name,arguments):
        from .native_classes import Expression,shape
        from .native_deque_bound_methods import APPEND,POP
        if name in APPEND:
            item=emitter.coerce(arguments[0],shape(owner.kind.record.element),node)
            side='front'if name=='appendleft'else'back'
            return Expression(emitter.at(f'{owner.code}.borrow_mut().push_{side}({item})',node),'none')
        if name in POP:
            side='front'if name=='popleft'else'back'
            code=emitter.at(f'{owner.code}.borrow_mut().pop_{side}().ok_or_else(||"IndexError: pop from an empty deque".to_owned())',node)
            return Expression(code,shape(owner.kind.record.element))
        if name=='rotate':
            amount=self._rotation(emitter,node,arguments[0])if arguments else'1_isize'
            rotation=emitter.fresh()
            return Expression(f'{{let {rotation}={amount};{owner.code}.borrow_mut().rotate({rotation})}}','none')
        return None
    def emit_method(self,emitter,node):
        from .native_classes import Expression,shape
        from .native_unions import project
        site=self.sites.get((emitter.plan.index,id(node)))
        if site is None or site.name=='construct':return None
        before,owner=emitter.capture(emitter.expression(node.func.value));arguments=[]
        for value in normalize_call(node).evaluation_order:
            setup,item=emitter.capture(emitter.expression(value.expression));before+=setup;arguments.append(item)
        wanted=emitter.kind(node)
        if site.name=='__init__':
            values=iter(arguments)
            bound=site.binding.capture(lambda expression,parameter:next(values),defaults={'iterable':None,'maxlen':Expression('()','none')}).by_name
            limit=emitter.fresh();before+='let '+limit+'='+self._maxlen(emitter,node,bound['maxlen'])+';'
        def leaf(kind,text):
            owner,read=emitter.fresh(),emitter.fresh();prefix='let '+owner+'=('+text+').clone();'
            if site.name=='__init__':
                code='{let mut state='+owner+'.borrow_mut();state.maxlen='+limit+';state.clear();}'
                if bound['iterable']is not None:code+=self._consume(emitter,node,Expression(owner,kind),bound['iterable'],site,extending=True)
                return '{'+prefix+code+'()}'
            if site.name in {'extend','extendleft'}:
                return '{'+prefix+self._consume(emitter,node,Expression(owner,kind),arguments[0],site,left=site.name=='extendleft',extending=True)+'()}'
            end=self.emit_end_operation(emitter,node,Expression(owner,kind),site.name,arguments)
            if end is not None:code=end.code;raw=end.kind
            elif site.name=='clear':code=owner+'.borrow_mut().clear()';raw='none'
            elif site.name=='reverse':code=owner+'.borrow_mut().reverse()';raw='none'
            elif site.name in {'count','index','remove'}:
                if kind in site.rich_searches:
                    from .native_deque_rich_search import emit as emit_rich_search
                    value=emit_rich_search(emitter,node,kind,owner,site.name,arguments)
                    return '{'+prefix+emitter.coerce(value,wanted,node)+'}'
                queue,item,position=emitter.fresh(),emitter.fresh(),emitter.fresh()
                element=shape(kind.record.element)
                from .native_float_identity import search_equal
                test=search_equal(emitter,Expression(item+'.clone()',element),Expression(arguments[0].code+'.clone()',arguments[0].kind),node)
                if site.name=='count':
                    code=('{let '+queue+'='+owner+'.borrow();let mut '+position+'=0_usize;for '+item+' in '+queue+'.iter(){if '+test+'{'+position+'+=1;}}class_from_usize('+position+')}')
                    raw='int'
                elif site.name=='index':
                    from .native_sequence_methods import _index_bound
                    adapter=emitter.sequence_adapter(node)
                    start,stop=emitter.fresh(),emitter.fresh()
                    start_value=_index_bound(adapter,arguments[1],'0_i128',node)if len(arguments)>1 else'0_i128'
                    stop_value='Some('+_index_bound(adapter,arguments[2],None,node)+')'if len(arguments)>2 else'None'
                    prefix+=f'let {start}={start_value};let {stop}={stop_value};'
                    found=emitter.at(f'native_deque_search(&**{owner}.borrow(),{start},{stop},|{item}|{test})',node)
                    code='class_from_usize('+found+')';raw='int'
                else:
                    missing=emitter.at('Err::<usize,String>("ValueError: deque.remove(x): x not in deque".to_owned())',node)
                    found=('{let '+queue+'='+owner+'.borrow();let found='+queue+'.iter().position(|'+item+'|'+test+');found}')
                    found_code='match '+found+'{Some(value)=>value,None=>'+missing+'}'
                    code='{let '+position+'='+found_code+';'+owner+'.borrow_mut().remove_at('+position+')}';raw='none'
            elif site.name=='insert':
                index=emitter.fresh();prefix+='let '+index+'='+self._rotation(emitter,node,arguments[0])+';'
                value=emitter.coerce(arguments[1],shape(kind.record.element),node)
                code=emitter.at(owner+'.borrow_mut().insert_at('+index+','+value+')',node);raw='none'
            else:code='Rc::new(RefCell::new(ClassDeque::from_deque('+emitter.at('native_deque_mapped_copy(&'+owner+'.borrow(),|value|value.clone())',node)+')))';raw=kind
            result=emitter.coerce(Expression(code,raw),wanted,node)
            return '{'+prefix+'let '+read+'='+result+';'+read+'}'
        return Expression('{'+before+project(owner.kind,owner.code,leaf)+'}',wanted)
    def runtime(self):
        if not any(record.emitted for record in self.records):return ''
        from .native_deques import HELPERS
        from .native_class_deque_cursors import RUNTIME
        return HELPERS+RUNTIME


def requires_frames(unit,analysis):
    if active_iteration_requires_frames(unit,analysis):return True
    import ast
    from .native_types import DequeType as OrdinaryDeque,immutable
    def deque(kind):return kind=='deque_int'or isinstance(kind,OrdinaryDeque)
    kinds={}
    for(definition,arguments),facts in analysis.scopes.items():
        if definition is not None and any(deque(kind)for kind in arguments):return True
        for site,kind in facts.expressions.items():kinds.setdefault(site,[]).append(kind)
    for node in ast.walk(unit.tree):
        if isinstance(node,ast.Assign):
            source=kinds.get(unit.ordinal(node.value),())
            if not any(deque(kind)for kind in source):continue
            if len(node.targets)>1:return True
            if isinstance(node.value,ast.Name)and any(isinstance(target,ast.Name)and unit.name_for(target)!=unit.name_for(node.value)for target in node.targets):return True
        if any(isinstance(kind,OrdinaryDeque)and not immutable(kind.element)for kind in kinds.get(unit.ordinal(node),())):return True
    return False


def active_iteration_requires_frames(unit,analysis):
    """Shared semantic MAY-alias facts select mutation-checked live iteration."""
    import ast
    from .native_constraints import Allocation,MethodValue
    from .references import BuiltinIdentity
    mutating={'append','appendleft','pop','popleft','clear','extend','extendleft','reverse','rotate','insert','remove'}
    def owners(value):return {part for part in getattr(value,'alternatives',())if isinstance(part,Allocation)and part.category=='deque'}
    for facts in analysis.scopes.values():
        for loop in ast.walk(unit.tree):
            if not isinstance(loop,ast.For):continue
            source=owners(facts.values.get(unit.ordinal(loop.iter)))
            if not source and isinstance(loop.iter,ast.Call):
                call=facts.calls.get(unit.ordinal(loop.iter))
                if call is not None and any(isinstance(identity,BuiltinIdentity)and identity.name in {'iter','enumerate','map','filter','zip','reversed'}for identity in call.identity.alternatives):
                    source={owner for value in(*call.positional,*(value for _,value in call.keywords))for owner in owners(value)}
            if not source:continue
            for statement in loop.body:
                for node in ast.walk(statement):
                    call=facts.calls.get(unit.ordinal(node))
                    if call is not None:
                        for identity in call.identity.alternatives:
                            if isinstance(identity,MethodValue)and identity.name in mutating and source&owners(identity.receiver):return True
                    if isinstance(node,ast.Subscript)and isinstance(node.ctx,(ast.Store,ast.Del))and source&owners(facts.values.get(unit.ordinal(node.value))):return True
    return False
