"""Typed graphlib.TopologicalSorter construction and lazy static order."""

from dataclasses import dataclass, field

from .native_types import EMPTY, EmptyType, ListType, TupleSequenceType, TupleType, alternatives


@dataclass(frozen=True)
class SorterType:
    index: int
    record: object = field(compare=False, hash=False, repr=False)
    _native_topology_sorter = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_python_type_name = 'TopologicalSorter'

    @property
    def _native_kind_tag(self):return f'topology_sorter_{self.index}'

    @property
    def rust(self):return f'ClassTopologySorter_{self.index}'

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return (shape(self.record.vertex),)


@dataclass
class Sorter:
    index: int
    vertex: object
    emitted: bool = False

    @property
    def kind(self):return SorterType(self.index,self)


@dataclass
class Call:
    result: object
    error: str | None = None
    cursor: object = None


def bind_graph(positional, keywords):
    keys = dict(keywords)
    if any(key != 'graph' for key in keys):
        bad = next(key for key in keys if key != 'graph')
        return None, f"TypeError: TopologicalSorter.__init__() got an unexpected keyword argument '{bad}'"
    if len(positional)>1:
        return None, f'TypeError: TopologicalSorter.__init__() takes from 1 to 2 positional arguments but {len(positional)+1} were given'
    if positional and 'graph' in keys:
        return None, "TypeError: TopologicalSorter.__init__() got multiple values for argument 'graph'"
    return (positional[0] if positional else keys.get('graph')), None


def supported_vertex(kind):
    if isinstance(kind, EmptyType) or kind in {'int','bool','int_bool','str','bytes','none'}:return True
    if isinstance(kind, TupleType):return all(supported_vertex(field) for field in kind.fields)
    if isinstance(kind, TupleSequenceType):return supported_vertex(kind.element)
    return False


class GraphlibAdapter:
    NAMES = frozenset({'TopologicalSorter'})
    TYPES = NAMES

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import Cell, ClassUnsupported, shape
        from .native_class_mappings import mapping_kind

        graph,error = bind_graph(positional,keywords)
        if error:return Call(factory(EMPTY),error)
        records=model.__dict__.setdefault('topology_sorters',{})
        key=plan.index,id(node)
        if key not in records:records[key]=Sorter(len(records),Cell())
        record=records[key]
        kinds=alternatives(shape(graph)) if graph is not None else ('none',)
        for kind in kinds:
            if kind in {None,'none'} or isinstance(kind, EmptyType):continue
            if not mapping_kind(kind) or kind.record.flavor!='dict':
                raise ClassUnsupported(node,'TopologicalSorter currently accepts a native dictionary of predecessor sequences or None',
                                       types=(('graph',kind),),proof='ordered builtin graph dictionary')
            model.contribute(record.vertex,kind.record.key,node)
            for group in alternatives(shape(kind.record.value)):
                if group is None and not model.final:continue
                if isinstance(group,EmptyType):continue
                if isinstance(group,TupleType):items=group.fields
                elif isinstance(group,(ListType,TupleSequenceType)):items=(group.element,)
                else:
                    raise ClassUnsupported(node,'TopologicalSorter predecessors need a native list or tuple',
                                           types=(('predecessors',group),),proof='ordered native predecessor sequence')
                for item in items:
                    if item is not None:model.contribute(record.vertex,model.cell_for_kind(item),node)
        if shape(record.vertex) is None and model.final:model.contribute(record.vertex,Cell(EMPTY),node)
        vertex=shape(record.vertex)
        if model.final and not supported_vertex(vertex):
            raise ClassUnsupported(node,'TopologicalSorter vertices need one proved builtin hash-key representation',
                                   types=(('vertex',vertex),),proof='typed hashable graph vertices')
        return Call(factory(record.kind))

    @staticmethod
    def emit(emitter,node,identity,record,positional,keywords):
        from .native import _string
        from .native_class_builtins import _error
        from .native_classes import Expression,shape
        from .native_unions import project

        wanted=shape(record.result)
        if record.error:return _error(emitter,node,wanted,_string(record.error)+'.to_owned()')
        graph,_=bind_graph(positional,keywords)
        sorter=wanted.record
        sorter.emitted=True
        name=emitter.fresh()
        setup=f'let mut {name}=ClassTopologicalSorter::new();'
        if graph is not None:
            setup+=project(graph.kind,graph.code,lambda kind,code:emit_graph(emitter,node,sorter,name,kind,code))+';'
        return Expression('{'+setup+'Rc::new(RefCell::new('+name+'))}',wanted)


def emit_graph(emitter,node,record,sorter,kind,code):
    from .native_classes import Expression,shape
    from .native_class_mappings import canonical
    from .native_unions import project

    if kind=='none':return '()'
    if isinstance(kind,EmptyType):return 'native_empty::<()>('+code+')'
    vertex=shape(record.vertex)
    key_kind,groups=shape(kind.record.key),shape(kind.record.value)
    if isinstance(key_kind,EmptyType) or isinstance(groups,EmptyType):return '()'
    read,node_key,group,target,node_value=(emitter.fresh() for _ in range(5))

    def add(value):
        source=emitter.fresh()
        normalized=emitter.coerce(value,vertex,node)
        query=canonical(emitter,Expression(source,vertex))
        call=emitter.at(f'{sorter}.add_edge({target},{node_value}.clone(),{query},{source})',node)
        return f'let {source}={normalized};{call};'

    def predecessors(layout,text):
        if isinstance(layout,TupleType):
            return '{'+''.join(add(Expression(f'({text}).{i}.clone()',item)) for i,item in enumerate(layout.fields))+'}'
        member=emitter.fresh()
        setup=''
        if isinstance(layout,ListType):
            sequence=emitter.fresh()
            setup=f'let {sequence}=({text}).borrow();'
        else:sequence=f'({text}).as_slice()'
        body=add(Expression(f'{member}.clone()',layout.element))
        return '{'+setup+f'for {member} in {sequence}.iter(){{'+body+'}}'

    value=emitter.coerce(Expression(f'{node_key}.clone()',key_kind),vertex,node)
    query=canonical(emitter,Expression(node_value,vertex))
    identify=emitter.at(f'{sorter}.vertex({query},{node_value}.clone())',node)
    edges=project(groups,'(*'+group+')',predecessors)
    return (f'{{let {read}=({code}).borrow();for ({node_key},{group}) in {read}.entries.iter(){{'
            f'let {node_value}={value};let {target}={identify};{edges};'+'}}')


def analyze_method(model,plan,node,owner,arguments,keywords):
    from .native_classes import Cell,ClassUnsupported,shape
    from .native_exception_values import CLASSES
    from .native_iterator_hints import ABSENT

    kind=shape(owner)
    if not isinstance(kind,SorterType):return None
    name=node.func.attr
    if name!='static_order':
        raise ClassUnsupported(node,f'TopologicalSorter.{name}() is not implemented; static_order() is supported',
                               proof='native static topological ordering API')
    sites=model.__dict__.setdefault('topology_calls',{})
    key=plan.index,id(node)
    error=None
    if keywords:error=f"TypeError: TopologicalSorter.static_order() got an unexpected keyword argument '{keywords[0][0]}'"
    elif arguments:error=f'TypeError: TopologicalSorter.static_order() takes 1 positional argument but {len(arguments)+1} were given'
    if error:
        result=model.cell(plan,node,EMPTY)
        sites[key]=Call(result,error)
        return result
    iterator=model.iterators._record(plan,node,'graph_static_order')
    iterator.adapter=StaticOrder
    iterator.sorter=kind
    iterator.element=kind.record.vertex
    iterator.hint_protocol=ABSENT
    vertex=shape(iterator.element)
    if model.final and vertex is not None and not isinstance(vertex, EmptyType):
        iterator.cycle_error=model.exceptions.construct(plan,node,CLASSES['CycleError'],[Cell('str'),Cell('list',(iterator.element,))],[])
    result=model.cell(plan,node,iterator.kind)
    sites[key]=Call(result,cursor=iterator)
    return result


def emit_method(emitter,node,owner,wanted):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression
    record=emitter.model.topology_calls[emitter.plan.index,id(node)]
    if record.error:return _error(emitter,node,wanted,_string(record.error)+'.to_owned()')
    cursor=record.cursor
    cursor.emitted=True
    code=f'Rc::new(RefCell::new(ClassIteratorState_{cursor.index}{{source:ClassTopologicalCursor::new({owner.code})}}))'
    return Expression(code,cursor.kind)


class StaticOrder:
    @staticmethod
    def owned(record):return (record.sorter,)

    @staticmethod
    def demand(registry,plan,node,record,environment,active):return record.element

    @staticmethod
    def may_call(registry,record,seen):return False

    @staticmethod
    def fields(emitter,record):
        from .native_class_mappings import canonical_type
        from .native_classes import shape
        kind=shape(record.element)
        return f'source:ClassTopologicalCursor<{emitter.rust_type(kind)},{canonical_type(kind)}>'

    @staticmethod
    def pull(registry,emitter,node,value,active):
        from .native_classes import Expression,shape
        record=value.kind.record
        kind=shape(record.element)
        if isinstance(kind,EmptyType):return Expression('None::<NativeEmpty>',kind)
        result,cycle,exception=(emitter.fresh() for _ in range(3))
        from .native import _string
        args=[Expression('NativeText::from('+_string('nodes are in a cycle')+')','str'),
              Expression(f'class_list({cycle})',ListType(kind))]
        error=record.cycle_error
        constructed=emitter.model.exceptions.emit_construct(emitter,node,error,args,[],shape(error.result))
        raised=(f'class_exception_raise({exception}.payload.clone(),{exception}.trace.clone(),'
                f'{node.lineno},{emitter.location_code()})')
        started=emitter.at(f'Err::<Option<{emitter.rust_type(kind)}>,String>("ValueError: cannot prepare() after starting sort".to_owned())',node)
        code=(f'{{let {result}={{({value.code}).borrow_mut().source.next()}};match {result}{{'
              f'Ok(value)=>value,Err(ClassTopologicalFailure::Started)=>{started},'
              f'Err(ClassTopologicalFailure::Cycle({cycle}))=>{{let {exception}={constructed.code};return Err({raised});}}'+'}}')
        return Expression(code,kind)


def runtime(model,emitter):
    from .native_class_mappings import canonical_type
    from .native_classes import shape
    records=[record for record in getattr(model,'topology_sorters',{}).values() if record.emitted]
    if not records:return ''
    dictionaries=any(record.emitted and record.category=='dict' for record in model.mappings.records)
    hasher='NativeKeyBuildHasher' if dictionaries else 'std::collections::hash_map::RandomState'
    types=[]
    for record in records:
        vertex=shape(record.vertex)
        types.append(f'type {record.kind.rust}=Rc<RefCell<ClassTopologicalSorter<{emitter.rust_type(vertex)},{canonical_type(vertex)}>>>;')
    return RUNTIME.replace('GRAPH_KEY_HASHER',hasher)+'\n'+'\n'.join(types)


RUNTIME=r'''
struct ClassTopologicalEdge<K>{target:usize, original:K}
struct ClassTopologicalVertex<K>{original:K, incoming:usize, outgoing:Vec<ClassTopologicalEdge<K>>}
struct ClassTopologicalSorter<K,C>{
 ids:std::collections::HashMap<C,usize,GRAPH_KEY_HASHER>,
 vertices:Vec<ClassTopologicalVertex<K>>,
 ready:Vec<ClassTopologicalEdge<K>>,
 passed:bool,
}
enum ClassTopologicalFailure<K>{Started,Cycle(Vec<K>)}
impl<K:Clone,C:Eq+std::hash::Hash> ClassTopologicalSorter<K,C>{
 fn new()->Self{Self{ids:Default::default(),vertices:Vec::new(),ready:Vec::new(),passed:false}}
 fn vertex(&mut self,key:C,original:K)->Result<usize,String>{
  if let Some(&id)=self.ids.get(&key){return Ok(id);}
  self.ids.try_reserve(1).map_err(|_|"MemoryError".to_owned())?;
  self.vertices.try_reserve(1).map_err(|_|"MemoryError".to_owned())?;
  let id=self.vertices.len();
  self.ids.insert(key,id);
  self.vertices.push(ClassTopologicalVertex{original,incoming:0,outgoing:Vec::new()});
  Ok(id)
 }
 fn add_edge(&mut self,target:usize,original:K,key:C,predecessor:K)->Result<(),String>{
  let source=self.vertex(key,predecessor)?;
  let count=self.vertices[target].incoming.checked_add(1).ok_or_else(||"MemoryError".to_owned())?;
  self.vertices[source].outgoing.try_reserve(1).map_err(|_|"MemoryError".to_owned())?;
  self.vertices[source].outgoing.push(ClassTopologicalEdge{target,original});
  self.vertices[target].incoming=count;
  Ok(())
 }
 fn cycle(&self)->Option<Vec<K>>{
  let mut seen=vec![false;self.vertices.len()];
  let mut positions=vec![None;self.vertices.len()];
  let mut path:Vec<(usize,&K,usize)>=Vec::new();
  for (id,vertex) in self.vertices.iter().enumerate(){
   if seen[id]{continue;}
   seen[id]=true;
   positions[id]=Some(0);
   path.push((id,&vertex.original,0));
   while let Some((current,_,next))=path.last_mut(){
    let Some(edge)=self.vertices[*current].outgoing.get(*next) else{
     positions[*current]=None;
     path.pop();
     continue;
    };
    *next+=1;
    let target=edge.target;
    if let Some(start)=positions[target]{
     let mut cycle:Vec<K>=path[start..].iter().map(|entry|entry.1.clone()).collect();
     cycle.push(edge.original.clone());
     return Some(cycle);
    }
    if !seen[target]{
     seen[target]=true;
     positions[target]=Some(path.len());
     path.push((target,&edge.original,0));
    }
   }
  }
  None
 }
}
struct ClassTopologicalCursor<K,C>{
 graph:Rc<RefCell<ClassTopologicalSorter<K,C>>>,
 group:Vec<ClassTopologicalEdge<K>>,
 index:usize,
 started:bool,
 finished:bool,
}
impl<K:Clone,C:Eq+std::hash::Hash> ClassTopologicalCursor<K,C>{
 fn new(graph:Rc<RefCell<ClassTopologicalSorter<K,C>>>)->Self{
  Self{graph,group:Vec::new(),index:0,started:false,finished:false}
 }
 fn next(&mut self)->Result<Option<K>,ClassTopologicalFailure<K>>{
  if self.finished{return Ok(None);}
  if let Some(item)=self.group.get(self.index){self.index+=1;return Ok(Some(item.original.clone()));}
  let mut graph=self.graph.borrow_mut();
  if !self.started{
   self.started=true;
   if graph.passed{self.finished=true;return Err(ClassTopologicalFailure::Started);}
   if let Some(cycle)=graph.cycle(){self.finished=true;return Err(ClassTopologicalFailure::Cycle(cycle));}
   graph.ready=graph.vertices.iter().enumerate().filter(|(_,vertex)|vertex.incoming==0)
      .map(|(target,vertex)|ClassTopologicalEdge{target,original:vertex.original.clone()}).collect();
  }
  for node in self.group.drain(..){
   for index in 0..graph.vertices[node.target].outgoing.len(){
    let target=graph.vertices[node.target].outgoing[index].target;
    graph.vertices[target].incoming-=1;
    if graph.vertices[target].incoming==0{
     let original=graph.vertices[node.target].outgoing[index].original.clone();
     graph.ready.push(ClassTopologicalEdge{target,original});
    }
   }
  }
  self.group=std::mem::take(&mut graph.ready);
  if let Some(item)=self.group.first(){
   graph.passed=true;
   self.index=1;
   Ok(Some(item.original.clone()))
  }else{
   self.finished=true;
   Ok(None)
  }
 }
}
'''
