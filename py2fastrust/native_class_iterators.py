"""Typed, shared pull state for lazy builtin iterators on compiled frames.

Families are metadata over original source nodes. Runtime values contain only
concrete Rust payloads and cursor state; no Python operations are interpreted.
"""
import ast
from contextlib import contextmanager
from dataclasses import dataclass,field

from .call_semantics import Argument,CallArguments
from .native_types import alternatives,EMPTY,EmptyType


WHILE_TOOLS = frozenset({'takewhile', 'dropwhile'})


@dataclass(frozen=True)
class IteratorType:
    index:int
    record:object=field(compare=False,hash=False,repr=False)
    _native_reference_cloneable=True
    _native_class_iterator=True

    @property
    def _native_kind_tag(self):return "class_iterator_"+str(self.index)

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        record=self.record
        if hasattr(record,"adapter"):return record.adapter.owned(record)
        if record.operation=="map":
            return (*record.input_types,shape(record.callback))
        if record.operation=="zip":
            return record.input_types
        if record.operation=="enumerate":return (record.input_type,)
        if record.operation=="filter":
            return (record.input_type,shape(record.callback))
        return (shape(record.source),)


@dataclass
class IteratorRecord:
    index:int
    operation:str
    node:object
    plan:object
    source:object
    element:object
    callback:object=None
    input_type:object=None
    input_types:tuple=()
    demands:dict=field(default_factory=dict)
    emitted:bool=False
    hint_protocol:object=None

    @property
    def kind(self):return IteratorType(self.index,self)

    @property
    def uses_item_truth(self):return getattr(self, 'tool', None) not in WHILE_TOOLS


def iterator_kind(kind):return isinstance(kind,IteratorType)


@contextmanager
def demand_context(emitter,node):
    if node is None:
        yield
        return
    absent=object();previous=getattr(emitter,'iterator_demand_node',absent)
    emitter.iterator_demand_node=node
    try:yield
    finally:
        if previous is absent:del emitter.iterator_demand_node
        else:emitter.iterator_demand_node=previous


def demand_key(emitter,node):
    return emitter.plan.index,id(getattr(emitter,'iterator_demand_node',node))


def default_noniterable(model,kind):
    if kind in {'int','bool','int_bool','none','float'}or getattr(kind,'_native_function_reference',False):return True
    from .native_classes import InstanceType
    if isinstance(kind,InstanceType):
        owner=model.classes[kind.name]
        return not (owner.node.bases or getattr(owner,'subclassed',False)) and not {'__iter__','__getitem__'}.intersection(owner.methods)
    return False


def tuple_cursor_required(kind):
    from .native_types import TupleType
    return (isinstance(kind,TupleType)and len(set(kind.fields))>1 and
            not all(value in {'int','bool','int_bool'}for value in kind.fields))


class Iterators:
    def __init__(self,model):
        self.model=model
        self.records=[]
        self.sites={}
        self.mixed_sources={}
        self.repeat_hint_calls=set()

    def owns(self,kind):
        return iterator_kind(kind)and 0<=kind.index<len(self.records)and self.records[kind.index]is kind.record

    def needs_source_cursor(self,kind,*,for_loop=False):
        from .native_class_deque_cursors import needs_cursor
        from .native_source_iteration import has_protocol
        from .native_classes import domain
        parts=alternatives(kind)
        from .native_finite_cursors import members,mixed_members
        if members(self,kind)or mixed_members(self,kind):return True
        sequence_union=len(parts)>1 and any(domain(part)in {'list','tuple','tuple_sequence','range'}for part in parts)
        error_source=for_loop and any(default_noniterable(self.model,part)for part in parts)
        return sequence_union or error_source or any(isinstance(part,EmptyType)or part in {'str','bytes','stdin','stdin_buffer','stdin_file'}or getattr(part,'_native_bytearray',False)or getattr(part,'_native_memoryview',False)or getattr(part,'_native_array',False)or has_protocol(self.model,part)for part in parts) or needs_cursor(self.model,kind)

    def immediate_integer_map(self,plan,node,environment):
        """Retain eager word parsing only for consumers with no saved cursor."""
        from .references import BuiltinIdentity
        tree=getattr(getattr(plan,"source_unit",None),"tree",self.model.tree)
        parents={id(child):parent for parent in ast.walk(tree)for child in ast.iter_child_nodes(parent)}
        parent=parents.get(id(node))
        if isinstance(parent,ast.Assign):
            return (len(parent.targets)==1 and isinstance(parent.targets[0],(ast.Tuple,ast.List))
                    and not any(isinstance(item,ast.Starred)for item in parent.targets[0].elts))
        return (isinstance(parent,ast.Call)and len(parent.args)==1 and not parent.keywords
                and self.model.builtin_identity(plan,parent.func,environment)==BuiltinIdentity("list"))

    def _reversible_mapping(self,kind):
        from .native_classes import shape as shape_of
        from .native_types import alternatives
        """dict and its keys/values/items views implement __reversed__; sets do not."""
        from .native_class_mappings import mapping_kind
        from .native_mapping_views import view_kind
        if view_kind(kind):return all(self._reversible_mapping(part)for part in alternatives(shape_of(kind.record.source)))
        return mapping_kind(kind)and kind.record.category=='dict'

    def _record(self,plan,node,operation,identity=None):
        from .native_classes import Cell
        key=plan.index,id(node),operation,identity
        if key not in self.sites:
            record=IteratorRecord(len(self.records),operation,node,plan,Cell(),Cell())
            if operation in {"filter","map"}:record.callback=Cell()
            self.sites[key]=record;self.records.append(record)
        return self.sites[key]

    def _contribute(self,destination,value,node):
        if not self.model.namespace.contribute(destination,value,node,force=True):
            self.model.contribute(destination,value,node)

    def source(self,plan,node,value,identity=None,*,operation="source",environment=None,protocol_identity=None):
        from .native_classes import ClassUnsupported,shape,tuple_cell
        kind=shape(value)
        from .native_bytearray import source_cursor as bytearray_cursor
        bytearray=bytearray_cursor(self,plan,node,value,identity,operation)
        if bytearray is not None:return bytearray
        from .native_memoryview import source_cursor as memoryview_cursor
        view=memoryview_cursor(self,plan,node,value,identity,operation)
        if view is not None:return view
        from .native_arrays import source_cursor
        array=source_cursor(self,plan,node,value,identity,operation)
        if array is not None:return array
        from .native_stdin_iteration import source_cursor as stdin_cursor
        lines=stdin_cursor(self,plan,node,value,identity,operation)
        if lines is not None:return lines
        if operation=='source':
            from .native_source_iteration import analyze
            protocol=analyze(self,plan,node,value,environment,identity=protocol_identity)
            if protocol is not None:return protocol
        if iterator_kind(kind)and operation=="source":return kind
        from .native_finite_cursors import members,analyze_mixed
        if operation=='source':
            if members(self,kind):return kind
            mixed=analyze_mixed(self,plan,node,value,identity,environment)
            if mixed is not None:return mixed
        record=self._record(plan,node,operation,identity)
        from .native_iterator_hints import SourceHint
        record.hint_protocol=SourceHint(reverse=operation=='reverse')
        self._contribute(record.source,value,node)
        root=record.source.root()
        from .native_classes import Cell
        choices=list(root.args)if root.tag=="union"else[root]
        while choices:
            choice=choices.pop()
            choice=choice.root()
            if choice.tag=="union":
                choices.extend(choice.args)
                continue
            from .native_types import EmptyType
            if isinstance(choice.tag,EmptyType):
                self._contribute(record.element,Cell(EMPTY),node)
                continue
            if operation=="reverse":
                deque_element=self.model.deques.element(shape(choice))
                if deque_element is not None:self._contribute(record.element,deque_element,node)
                elif choice.tag in {"list","tuple","tuple_sequence","range","str","bytes"}or tuple_cell(choice):
                    item=self.model.item(choice,node)
                    if tuple_cell(choice)and not choice.args:item=Cell(EMPTY)
                    self._contribute(record.element,item,node)
                elif choice.tag in {"int","bool","int_bool","none","float"}:self._contribute(record.element,Cell(EMPTY),node)
                elif(self.model.mappings.views.element(shape(choice))is not None
                     and not getattr(shape(choice),'_native_set_cursor',False)and self._reversible_mapping(shape(choice))):
                    self._contribute(record.element,self.model.mappings.views.element(shape(choice)),node)
                elif choice.tag is not None:
                    raise ClassUnsupported(node,"reversed() needs a registered reverse cursor for this sequence or its user __reversed__/__len__/__getitem__ protocol; the builtin sequence/deque reverse providers do not implement that user protocol",types=(("source",shape(choice)),),proof="registered reverse iteration protocol")
                continue
            if choice.tag in {"list","tuple","tuple_sequence","range","str","bytes"}or tuple_cell(choice):
                item=self.model.item(choice,node)
                if tuple_cell(choice)and not choice.args:
                    # No Python value inhabits the immutable empty tuple.
                    item=Cell(EMPTY)
                self._contribute(record.element,item,node)
            elif self.model.deques.element(shape(choice))is not None:
                self._contribute(record.element,self.model.deques.element(shape(choice)),node)
            elif self.model.mappings.views.element(shape(choice))is not None:
                self._contribute(record.element,self.model.mappings.views.element(shape(choice)),node)
            elif choice.tag is not None and all(default_noniterable(self.model,branch)for branch in alternatives(shape(choice))):
                # Construction raises before a noniterable can yield a value.
                # It must not add a fictitious None to valid source payloads.
                self._contribute(record.element,Cell(EMPTY),node)
            elif choice.tag is not None:
                raise ClassUnsupported(node,"this iterable needs its user __iter__/__next__ or container iteration protocol; no typed pull-state adapter is registered",types=(("iterable",shape(choice)),),proof="typed iterator construction protocol")
        return record.kind

    def filter(self,plan,node,callback,source,environment=None,*,tool=None):
        from .native_classes import Cell
        record=self._record(plan,node,"filter",tool)
        if tool is not None:record.tool=tool
        from .native_iterator_hints import ABSENT
        record.hint_protocol=ABSENT
        self._contribute(record.callback,callback,node)
        record.input_type=self.source(plan,node,source,environment=environment)
        self._contribute(record.element,self.item(record.input_type),node)
        return Cell(record.kind)

    def map(self,plan,node,callback,sources,environment=None):
        from .native_classes import Cell
        record=self._record(plan,node,"map")
        from .native_iterator_hints import ABSENT
        record.hint_protocol=ABSENT
        self._contribute(record.callback,callback,node)
        record.input_types=tuple(self.source(plan,node,source,("map",index),environment=environment)
                                for index,source in enumerate(sources))
        if any(isinstance(self.model.item(Cell(kind),node).root().tag,EmptyType)
               for kind in record.input_types):
            self._contribute(record.element,Cell(EMPTY),node)
        return Cell(record.kind)

    def zip(self,plan,node,sources,environment=None):
        from .native_classes import Cell
        record=self._record(plan,node,"zip")
        from .native_iterator_hints import ABSENT
        record.hint_protocol=ABSENT
        record.input_types=tuple(self.source(plan,node,source,("zip",index),environment=environment)
                                for index,source in enumerate(sources))
        if not sources:self._contribute(record.element,Cell(EMPTY),node)
        return Cell(record.kind)

    def item(self,kind):
        from .native_finite_cursors import item
        result=item(self,kind)
        return result if result is not None else kind.record.element

    def demand(self,plan,node,value,environment,active=()):
        from .native_classes import Cell,Environment,ClassUnsupported,shape
        from .native_source_iteration import has_protocol
        if has_protocol(self.model,shape(value)):
            return self.demand(plan,node,Cell(self.source(plan,node,value,environment=environment)),environment,active)
        if getattr(shape(value),'_native_class_generator',False):return self.model.generators.demand(plan,node,value,environment)
        from .native_finite_cursors import members
        from .native_types import UnionType
        if isinstance(value.root().tag,UnionType)and members(self,value.root().tag):
            value=self.model.cell_for_kind(value.root().tag)
        if value.root().tag=="union":
            result=Cell();branches=[]
            for choice in value.root().args:
                inside=Environment(environment)
                self._contribute(result,self.demand(plan,node,choice,inside,active),node)
                branches.append(inside)
            if branches:
                joined=branches[0]
                for branch in branches[1:]:joined=self.model.join(joined,branch,node,"iterator_union")
                self.model.replace_environment(environment,joined)
            return result
        kind=shape(value)
        if isinstance(kind,EmptyType):return Cell(EMPTY)
        if value.root().tag=="enumerate":return Cell("tuple",(Cell("int"),self.demand(plan,node,value.root().args[0],environment,active)))
        if not iterator_kind(kind):return self.model.item(value,node)
        record=kind.record
        if record.index in active:
            raise ClassUnsupported(node,"recursive lazy iterator source ownership needs a recursive typed pull adapter; the finite source graph is not established",proof="finite iterator source graph")
        if hasattr(record,"adapter"):return record.adapter.demand(self,plan,node,record,environment,active)
        if record.operation in {"map","zip"}:
            items=[self.demand(plan,node,Cell(source),environment,active+(record.index,))
                   for source in record.input_types]
            if record.operation=="zip":
                if not items or any(isinstance(shape(item),EmptyType)for item in items):
                    self._contribute(record.element,Cell(EMPTY),node)
                elif all(item.root().tag is not None for item in items):
                    self._contribute(record.element,Cell("tuple",tuple(items)),node)
            elif all(item.root().tag is not None for item in items)and not any(
                    isinstance(shape(item),EmptyType)for item in items):
                from .native_aot_callables import analyze_values
                metadata=CallArguments(tuple(Argument(record.node)for _ in items),())
                site=analyze_values(self.model.callable_cells,plan,node,record.callback,
                    metadata,items,[],environment,identity=("iterator_callback",record.index))
                record.demands[(plan.index,id(node))]=site
                self._contribute(record.element,site.result,node)
        elif record.operation=="enumerate":
            from .native_enumerate import contribute_element
            item=self.demand(plan,node,Cell(record.input_type),environment,active+(record.index,))
            contribute_element(self,record,item,node)
        elif record.operation=="filter":
            self.demand(plan,node,Cell(record.input_type),environment,active+(record.index,))
            callback=record.callback
            from .native_types import alternatives
            from .native_source_lengths import analyze_truth
            # filter tests the item (None predicate) or the predicate result; a source __bool__/__len__ may run.
            truth=('filter_truth',record.index)
            if record.uses_item_truth and not isinstance(shape(record.element),EmptyType)and any(branch=="none"for branch in alternatives(shape(callback))):
                analyze_truth(self.model,plan,node,record.element,environment,identity=truth)
            if not isinstance(shape(record.element),EmptyType)and any(branch!="none" or not record.uses_item_truth for branch in alternatives(shape(callback))):
                from .native_aot_callables import analyze_values
                metadata=CallArguments((Argument(record.node),),())
                inside=Environment(environment)
                site=analyze_values(self.model.callable_cells,plan,node,callback,metadata,
                    [record.element],[],inside,identity=("iterator_callback",record.index))
                record.demands[(plan.index,id(node))]=site
                analyze_truth(self.model,plan,node,site.result,inside,identity=truth)
                self.model.replace_environment(environment,self.model.join(environment,inside,node,"iterator_callback"))
        return record.element

    def may_call(self,kind,seen=frozenset()):
        from .native_classes import shape
        from .native_finite_cursors import members
        parts=members(self,kind)
        if parts:return any(self.may_call(part,seen)for part in parts)
        if not iterator_kind(kind)or kind.index in seen:return False
        record=kind.record
        if hasattr(record,"adapter"):return record.adapter.may_call(self,record,seen)
        if record.operation=="enumerate":return self.may_call(record.input_type,seen|{kind.index})
        return record.operation=="map"or(record.operation=="zip"and any(self.may_call(source,seen|{kind.index})for source in record.input_types))or(record.operation=="filter"and(shape(record.callback)!="none"or self.may_call(record.input_type,seen|{kind.index})))

    def effects(self,plan,node):
        return any((plan.index,id(node))in record.demands for record in self.records)

    def add_lifetime_edges(self,edges,targets):
        for record in self.records:
            edges[("iterator",record.index)]={target for kind in record.kind._native_owned_kinds
                if kind is not None for target in targets(kind)}
            if hasattr(getattr(record,'adapter',None),'lifetime_edges'):
                record.adapter.lifetime_edges(self.model,record,edges,targets)

    def snapshot(self):
        from .native_classes import shape
        from .native_finite_cursors import signature
        return tuple((record.operation,shape(record.source),shape(record.element),
                      shape(record.callback)if record.callback is not None else None,
                      None if record.input_type is None else signature(record.input_type),
                      tuple(signature(source)for source in record.input_types))
                     for record in self.records)

    def construct(self,emitter,node,source,*,kind=None,not_iterable=None,protocol_identity=None):
        from .native_classes import Expression,ClassUnsupported,shape,domain
        from .native_source_iteration import construct
        protocol=construct(self,emitter,node,source,identity=protocol_identity)
        if protocol is not None:return protocol
        from .native_finite_cursors import construct as finite_construct,construct_mixed
        finite=finite_construct(self,emitter,node,source,kind)
        if finite is not None:return finite
        mixed=construct_mixed(self,emitter,node,source,kind,not_iterable)
        if mixed is not None:return mixed
        from .native_bytearray import construct_cursor as bytearray_cursor
        bytearray=bytearray_cursor(self,emitter,node,source,kind)
        if bytearray is not None:return bytearray
        from .native_memoryview import construct_cursor as memoryview_cursor
        view=memoryview_cursor(self,emitter,node,source,kind)
        if view is not None:return view
        from .native_arrays import construct_cursor
        array=construct_cursor(self,emitter,node,source,kind)
        if array is not None:return array
        from .native_stdin_iteration import construct_cursor as stdin_cursor
        lines=stdin_cursor(self,emitter,node,source,kind)
        if lines is not None:return lines
        kind=kind or self.sites[(emitter.plan.index,id(node),"source",None)].kind
        if iterator_kind(source.kind):return source
        record=kind.record;record.emitted=True
        from .native_types import EmptyType
        if isinstance(source.kind,EmptyType):
            return Expression('native_empty::<'+emitter.rust_type(kind)+'>('+source.code+')',kind)
        tag=domain(source.kind)
        from .native_unions import project,union_kind
        if union_kind(source.kind):
            code=project(source.kind,source.code,lambda branch,code:self.construct(emitter,node,Expression(f"({code}).clone()",branch),kind=kind,not_iterable=not_iterable).code)
            return Expression(code,kind)
        if getattr(source.kind,'_native_class_deque',False):
            from .native_class_deque_cursors import construct
            payload=construct(source.kind,source.code,reverse=record.operation=="reverse")
        elif record.operation=="reverse"and tag in {"list","tuple","tuple_sequence","range","str","bytes"}:
            from .native_class_reverse_iterators import construct as construct_reverse
            payload=construct_reverse(emitter,node,source)
        elif self.model.mappings.views.element(source.kind)is not None:payload=self.model.mappings.views.construct_cursor(emitter,source.kind,source.code,reverse=record.operation=="reverse")
        elif tag=="range":payload=source.code+".iter()"
        elif tag in {"list","tuple","tuple_sequence","str","bytes"}:payload="Some("+source.code+")"
        else:
            from .native_class_builtins import _type_name
            name=_type_name(emitter,source,node)
            error=f'format!("TypeError: \'{{}}\' object is not iterable",{name})'
            if record.operation=="reverse":error=f'format!("TypeError: \'{{}}\' object is not reversible",{name})'
            if not_iterable is not None:error=not_iterable(source)
            return Expression(emitter.at(f'Err::<ClassIterator_{record.index},String>({error})',node),kind)
        full=shape(record.source)
        if union_kind(full):
            index=alternatives(full).index(source.kind)
            payload=f"ClassIteratorSource_{record.index}::V{index}({payload})"
        return Expression(f"Rc::new(RefCell::new(ClassIteratorState_{record.index}{{source:{payload},index:0}}))",kind)

    def emit_filter(self,emitter,node,callback,source,wanted):
        from .native_classes import Expression
        record=wanted.record;record.emitted=True
        inner=self.construct(emitter,record.node,source,kind=record.input_type)
        latched = ',latched:false' if getattr(record, 'tool', None) in WHILE_TOOLS else ''
        return Expression(f"Rc::new(RefCell::new(ClassIteratorState_{record.index}{{source:{inner.code},callback:{callback.code}{latched}}}))",wanted)

    def emit_map(self,emitter,node,callback,sources,strict,wanted):
        return self.emit_multiple(emitter,node,sources,strict,wanted,callback)

    def emit_multiple(self,emitter,node,sources,strict,wanted,callback=None):
        from .native_classes import Expression
        record=wanted.record;record.emitted=True
        before=[];fields=[]
        from .native_builtin_singletons import has_singleton
        if has_singleton(strict.kind):
            checked=emitter.fresh()
            before.append("let "+checked+"="+emitter.truth(strict,node)+";")
            strict=Expression(checked,"bool")
        for index,(source,kind)in enumerate(zip(sources,record.input_types)):
            setup,value=emitter.capture(self.construct(emitter,node,source,kind=kind))
            before.append(setup);fields.append(f"source_{index}:{value.code}")
        if callback is not None:fields.append("callback:"+callback.code)
        fields.append("strict:"+emitter.truth(strict,node))
        return Expression("{"+"".join(before)+f"Rc::new(RefCell::new(ClassIteratorState_{record.index}{{"+",".join(fields)+"}))}",wanted)

    def pull(self,emitter,node,value,active=(),*,stop=None,clear_stop_if=None,demand_node=None):
        from .native_classes import Expression
        from .native_iterator_stop_policy import context,boundary
        handle=emitter.fresh()
        with context(emitter)as(marker,owner),demand_context(emitter,demand_node):
            pulled=self._pull(emitter,node,Expression(handle,value.kind),active)
        from .native_statement_lifetimes import _single_block
        # A pulled block as the tail of this block would be reported by rustc
        # as unnecessary braces; its statements can share this block's scope.
        inner=pulled.code[1:-1]if pulled.code.startswith('{')and _single_block(pulled.code)else pulled.code
        pulled=Expression("{let "+handle+"=&("+value.code+");"+inner+"}",pulled.kind)
        if stop is None:stop='clear'if owner else'propagate'
        assert stop in {'clear','propagate'}
        clear=clear_stop_if if clear_stop_if is not None else stop=='clear'
        if owner or clear is not False:return boundary(emitter,node,pulled,marker,clear=clear,owner=owner)
        return pulled

    def _pull(self,emitter,node,value,active=()):
        from .native_classes import ClassUnsupported,Expression,shape,domain
        from .native_finite_cursors import pull as finite_pull
        finite=finite_pull(self,emitter,node,value,active)
        if finite is not None:return finite
        kind=value.kind
        if not iterator_kind(kind):raise ClassUnsupported(node)
        record=kind.record;record.emitted=True
        if record.index in active:raise ClassUnsupported(node,"recursive iterator source pull is not yet representable",proof="finite iterator source graph")
        item_kind=shape(record.element)
        if item_kind is None:raise ClassUnsupported(node,"the iterator's element storage remains unresolved",proof="solved lazy iterator element type")
        if hasattr(record,"adapter"):return record.adapter.pull(self,emitter,node,value,active)
        if record.operation=="enumerate":
            from .native_enumerate import pull
            return pull(self,emitter,node,value,active)
        if record.operation in {"map","zip"}:return self._pull_multiple(emitter,node,value,active)
        if isinstance(item_kind,EmptyType):return Expression("None::<NativeEmpty>",item_kind)
        state=emitter.fresh();item=emitter.fresh()
        if record.operation=="filter":
            return self._pull_filter(emitter, node, value, active, item_kind)
        tag=domain(shape(record.source))
        begin="{let mut "+state+"="+value.code+".borrow_mut();"
        from .native_unions import union_kind
        if union_kind(shape(record.source)):
            old_index=emitter.fresh();advance=emitter.fresh();source=emitter.fresh()
            arms=[]
            for index,source_kind in enumerate(alternatives(shape(record.source))):
                body=self._union_source_pull(emitter,node,record,source_kind,source,old_index,item_kind)
                arms.append(f"ClassIteratorSource_{record.index}::V{index}({source})=>{body}")
            return Expression(begin+f"let {old_index}={state}.index;let ({item},{advance})=match &mut {state}.source{{"+
                ",".join(arms)+f"}};{state}.index+={advance};{item}"+"}",item_kind)
        if(record.operation=="reverse"and not getattr(shape(record.source),'_native_class_deque',False)
           and self.model.mappings.views.element(shape(record.source))is None):
            from .native_class_reverse_iterators import pull as pull_reverse
            return Expression(begin+pull_reverse(emitter,node,shape(record.source),state+'.source',item_kind)+'}',item_kind)
        if tag=="range":
            current=state+".source.next()"
            if item_kind!='int':current+='.map(|value|'+emitter.coerce(Expression('value','int'),item_kind,node)+')'
            return Expression(begin+current+'}',item_kind)
        if getattr(shape(record.source),'_native_class_deque',False):
            from .native_class_deque_cursors import pull
            return Expression(begin+pull(emitter,node,shape(record.source),state+'.source',item_kind)+'}',item_kind)
        if self.model.mappings.views.element(shape(record.source))is not None:
            return Expression(begin+self.model.mappings.views.pull_cursor(emitter,node,shape(record.source),state+'.source',item_kind)+'}',item_kind)
        if tag=="tuple":
            source_kind=shape(record.source)
            arms=[]
            for index,old in enumerate(source_kind.fields):
                code=emitter.coerce(Expression(f"{state}.source.as_ref().unwrap().{index}.clone()",old),item_kind,node)
                arms.append(str(index)+"=>Some("+code+")")
            current="match "+state+".index{"+",".join(arms+["_=>None"])+"}"
        elif tag=="tuple_sequence":current=f"{state}.source.as_ref().and_then(|value|value.as_slice().get({state}.index).cloned())"
        elif tag=="list":current=f"{{{state}.source.as_ref().and_then(|value|value.borrow().get({state}.index).cloned())}}"
        elif tag=="bytes":current=f"{state}.source.as_ref().and_then(|value|value.get({state}.index)).map(|value|class_from_usize(*value as usize))"
        elif tag=="str":
            if emitter.model.string_mode=="ascii":
                current=f"{state}.source.as_ref().and_then(|value|value.as_bytes().get({state}.index)).map(|value|NativeText::from(*value as char))"
            else:
                character=emitter.fresh()
                code=(begin+f"let {character}={state}.source.as_ref().and_then(|value|value.get({state}.index..)).and_then(|value|value.chars().next());"
                      f"if let Some({character})={character}{{{state}.index+={character}.len_utf8();Some("+emitter.coerce(Expression(f"NativeText::from({character})",'str'),item_kind,node)+f")}}else{{{state}.source=None;None}}"+"}")
                return Expression(code,item_kind)
        else:return Expression("None::<"+emitter.rust_type(item_kind)+">",item_kind)
        if tag in {"list","tuple_sequence","bytes","str"}:
            source_kind=shape(record.source)
            original=(source_kind.element if tag in {"list","tuple_sequence"}else"int"if tag=="bytes"else"str")
            if original!=item_kind:current+='.'+'map(|value|'+emitter.coerce(Expression('value',original),item_kind,node)+')'
        return Expression(begin+f"let {item}={current};if {item}.is_some(){{{state}.index+=1;}}else{{{state}.source=None;}}{item}"+"}",item_kind)

    def _pull_multiple(self,emitter,node,value,active):
        from .native_classes import Expression,shape,ClassUnsupported
        from .native_aot_callables import emit_values
        from .native import _string
        record=value.kind.record
        if not record.input_types:return Expression("None::<NativeEmpty>",EMPTY)
        state=emitter.fresh();callback=emitter.fresh();strict=emitter.fresh()
        sources=[emitter.fresh()for _ in record.input_types]
        prefix=[callback]if record.operation=="map"else[]
        stored_prefix=[state+".callback.clone()"]if record.operation=="map"else[]
        capture=",".join(prefix+[strict]+sources)
        stored=",".join(stored_prefix+[state+".strict"]+
                        [f"{state}.source_{index}.clone()"for index in range(len(sources))])
        code="{let ("+capture+")={let "+state+"="+value.code+".borrow();("+stored+")};"
        label="map_pull_"+emitter.fresh()
        code+="'"+label+":{"
        items=[]
        for index,(source,kind)in enumerate(zip(sources,record.input_types)):
            pulled=self.pull(emitter,node,Expression(source,kind),active+(record.index,),stop='propagate',clear_stop_if=strict)
            item=emitter.fresh();items.append(Expression(item,pulled.kind))
            if index:
                message=f"ValueError: {record.operation}() argument {index+1} is shorter than argument{'s'if index>1 else''} "+("1-"+str(index)if index>1 else"1")
                absent="if "+strict+"{"+emitter.at(f"Err::<(),String>({_string(message)}.to_owned())",node)+";}"
            else:
                checks=[]
                for other_index,(other,other_kind)in enumerate(zip(sources[1:],record.input_types[1:]),1):
                    later=self.pull(emitter,node,Expression(other,other_kind),active+(record.index,),stop='clear')
                    message=f"ValueError: {record.operation}() argument {other_index+1} is longer than argument{'s'if other_index>1 else''} "+("1-"+str(other_index)if other_index>1 else"1")
                    checks.append("if ("+later.code+").is_some(){"+emitter.at(f"Err::<(),String>({_string(message)}.to_owned())",node)+";}")
                absent="if "+strict+"{"+"".join(checks)+"}"
            code+="let Some("+item+")=("+pulled.code+")else{"+absent+"break '"+label+" None;};"
        if any(isinstance(item.kind,EmptyType)for item in items):
            empty=next(item for item in items if isinstance(item.kind,EmptyType))
            result=emitter.fresh();wanted=shape(record.element)
            return Expression("{let "+result+":Option<"+emitter.rust_type(wanted)+">="+code+"match "+empty.code+"{}}};"+result+"}",wanted)
        if record.operation=="zip":
            from .native_types import TupleType
            raw=TupleType(tuple(item.kind for item in items))
            fields=[item.code for item in items]
            result=emitter.encoded("("+",".join(fields)+(","if len(fields)==1 else"")+")",raw,shape(record.element),node)
        else:
            site=record.demands.get(demand_key(emitter,node))
            if site is None:raise ClassUnsupported(node,"the deferred map callback has no matching typed demand proof",proof="deferred callable demand site")
            result=emit_values(emitter,node,site,Expression(callback,shape(record.callback)),items,[],shape(record.element))
        if record.operation=="map":code+=self._callback_result(emitter,result).code+"}}"
        else:code+="Some("+result.code+")}}"
        return Expression(code,shape(record.element))

    def _callback_result(self,emitter,value):
        # Raw C pulls preserve the complete exception. Their actual Python
        # consumer decides whether StopIteration means exhaustion.
        from .native_classes import Expression
        return Expression('Some('+value.code+')',value.kind)

    def _union_source_pull(self,emitter,node,record,kind,source,index,item_kind):
        """One concrete source alternative; no source borrow crosses a callback."""
        from .native_classes import domain,Expression
        tag=domain(kind);item=emitter.fresh()
        if getattr(kind,'_native_class_deque',False):
            from .native_class_deque_cursors import pull
            return '('+pull(emitter,node,kind,'(*'+source+')',item_kind)+',0)'
        if record.operation=="reverse"and self.model.mappings.views.element(kind)is None:
            from .native_class_reverse_iterators import pull as pull_reverse
            return '('+pull_reverse(emitter,node,kind,'(*'+source+')',item_kind)+',0)'
        if self.model.mappings.views.element(kind)is not None:
            current=self.model.mappings.views.pull_cursor(emitter,node,kind,'(*'+source+')',item_kind)
            return '('+current+',0)'
        if tag=="range":current=source+".next()";advance="0"
        elif tag=="list":
            current=f"{source}.as_ref().and_then(|value|value.borrow().get({index}).cloned())";advance="1"
        elif tag=="tuple_sequence":
            current=f"{source}.as_ref().and_then(|value|value.as_slice().get({index}).cloned())";advance="1"
        elif tag=="bytes":
            current=f"{source}.as_ref().and_then(|value|value.get({index})).map(|value|class_from_usize(*value as usize))";advance="1"
        elif tag=="str":
            if emitter.model.string_mode=="ascii":
                current=f"{source}.as_ref().and_then(|value|value.as_bytes().get({index})).map(|value|NativeText::from(*value as char))"
                advance="1"
            else:
                current=f"{source}.as_ref().and_then(|value|value.get({index}..)).and_then(|value|value.chars().next()).map(NativeText::from)"
                advance=f"{item}.as_ref().map_or(0,|value|value.len())"
        elif tag=="tuple":
            arms=[]
            for field,old in enumerate(kind.fields):
                code=emitter.coerce(Expression(f"{source}.as_ref().unwrap().{field}.clone()",old),item_kind,node)
                arms.append(f"{field}=>Some({code})")
            current="match "+index+"{"+",".join(arms+["_=>None"])+"}";advance="1"
            return f"{{let {item}:{'Option<'+emitter.rust_type(item_kind)+'>'}={current};if {item}.is_none(){{*{source}=None;}}({item},{advance})}}"
        else:return f"(None::<{emitter.rust_type(item_kind)}>,0)"
        old_kind=("str"if tag=="str"else"int"if tag in {"bytes","range"}else kind.element)
        converted=emitter.coerce(Expression("value",old_kind),item_kind,node)
        clear=""if tag=="range"else f"if {item}.is_none(){{*{source}=None;}}"
        return f"{{let {item}={current};let advance={advance};{clear}({item}.map(|value|{converted}),advance)}}"

    def _pull_filter(self, emitter, node, value, active, item_kind):
        from .native_classes import Expression, shape
        record = value.kind.record
        tool = getattr(record, 'tool', None)
        cursor, source, callback, item, decision = (emitter.fresh() for _ in range(5))
        nested = self.pull(emitter, node, Expression(source, record.input_type), active + (record.index,))
        condition = self._predicate(emitter, node, record, Expression(callback, shape(record.callback)), Expression(item, item_kind))
        code = f'{{let {cursor}={value.code};loop{{'
        if tool == 'takewhile':code += f'if {cursor}.borrow().latched{{break None;}}'
        code += f'let {source}={cursor}.borrow().source.clone();let Some({item})=({nested.code})else{{break None;}};'
        if tool == 'dropwhile':code += f'if {cursor}.borrow().latched{{break Some({item});}}'
        code += f'let {callback}={cursor}.borrow().callback.clone();let Some({decision})=({condition})else{{break None;}};'
        if tool == 'takewhile':
            code += f'if {decision}{{break Some({item});}}{cursor}.borrow_mut().latched=true;break None;'
        elif tool == 'dropwhile':
            code += f'if !{decision}{{{cursor}.borrow_mut().latched=true;break Some({item});}}'
        else:
            negate = '!' if tool == 'filterfalse' else ''
            code += f'if {negate}{decision}{{break Some({item});}}'
        return Expression(code + '}}', item_kind)

    def _predicate(self,emitter,node,record,callback,item):
        from .native_classes import Expression,ClassUnsupported,shape
        from .native_unions import project,union_kind
        from .native_aot_callables import emit_values
        truth=('filter_truth',record.index)
        def branch(kind,code):
            if kind=="none" and record.uses_item_truth:return 'Some('+emitter.truth(item,node,identity=truth)+')'
            site=record.demands.get(demand_key(emitter,node))
            if site is None:raise ClassUnsupported(node,"the deferred predicate has no matching typed demand proof",proof="deferred callable demand site")
            result=emit_values(emitter,node,site,Expression("("+code+").clone()",kind),[Expression(item.code+".clone()",item.kind)],[],shape(site.result))
            temporary=emitter.fresh()
            optional=self._callback_result(emitter,result)
            return 'match '+optional.code+'{Some('+temporary+')=>Some('+emitter.truth(Expression(temporary,result.kind),node,identity=truth)+'),None=>None}'
        if union_kind(callback.kind):return project(callback.kind,callback.code,branch)
        return branch(callback.kind,callback.code)

    def runtime(self,emitter):
        from .native_classes import shape,domain,ClassUnsupported
        result=[]
        if any(record.emitted and record.operation=='itertools_tee' for record in self.records):
            from .native_itertools_tee import RUNTIME
            result.append(RUNTIME)
        if any(record.emitted and isinstance(shape(record.element),EmptyType)for record in self.records):
            from .native_constraint_lowering import EMPTY_HELPERS
            result.append(EMPTY_HELPERS)
        # Every family has a concrete payload; aliases clone only the Rc handle.
        for record in self.records:
            if not record.emitted:continue
            if hasattr(record,"adapter"):fields=record.adapter.fields(emitter,record)
            elif record.operation in {"map","zip"}:
                fields=",".join(f"source_{index}:{emitter.rust_type(source)}"for index,source in enumerate(record.input_types))
                if record.operation=="map":fields+=f",callback:{emitter.rust_type(shape(record.callback))}"
                fields+=(","if fields else"")+"strict:bool"
            elif record.operation=="enumerate":fields=f"source:{emitter.rust_type(record.input_type)},index:NativeInt"
            elif record.operation=="filter":
                fields=f"source:{emitter.rust_type(record.input_type)},callback:{emitter.rust_type(shape(record.callback))}"
                if getattr(record, 'tool', None) in WHILE_TOOLS:fields += ',latched:bool'
            else:
                kind=shape(record.source);tag=domain(kind)
                from .native_unions import union_kind
                if union_kind(kind):
                    variants=[]
                    for index,choice in enumerate(alternatives(kind)):
                        from .native_class_deque_cursors import cursor_payload
                        from .native_class_reverse_iterators import payload as reverse_payload
                        payload=cursor_payload(emitter,choice,reverse=record.operation=="reverse")or (reverse_payload(emitter,choice)if record.operation=="reverse"and self.model.mappings.views.element(choice)is None else self.model.mappings.views.cursor_payload(emitter,choice)or("NativeRange"if domain(choice)=="range"else"Option<"+emitter.rust_type(choice)+">"))
                        variants.append(f"V{index}({payload})")
                    result.append(f"enum ClassIteratorSource_{record.index}{{"+",".join(variants)+"}")
                    payload=f"ClassIteratorSource_{record.index}"
                else:
                    from .native_class_deque_cursors import cursor_payload
                    from .native_class_reverse_iterators import payload as reverse_payload
                    payload=cursor_payload(emitter,kind,reverse=record.operation=="reverse")or (reverse_payload(emitter,kind)if record.operation=="reverse"and self.model.mappings.views.element(kind)is None else self.model.mappings.views.cursor_payload(emitter,kind)or("NativeRange"if tag=="range"else"Option<"+emitter.rust_type(kind)+">"))
                fields=f"source:{payload},index:usize"
            result.append(f"type ClassIterator_{record.index}=Rc<RefCell<ClassIteratorState_{record.index}>>;struct ClassIteratorState_{record.index}{{{fields}}}")
        if any(record.emitted and record.operation=="reverse"for record in self.records):
            from .native_class_reverse_iterators import runtime as reverse_runtime
            result.insert(0,reverse_runtime(emitter))
        from .native_retained_generators import runtime as retained_runtime
        retained=retained_runtime(self.model)
        if retained:result.append(retained)
        return "\n".join(result)


def _immediate_text_join(unit,analysis,parent,node):
    """``sep.join(map(...))`` on a builtin str receiver consumes the map at once.

    The ordinary backend's join consumer pulls it as a stream; text_join's own
    frame check still requires every pulled item to be a proved str.
    """
    from .native_constraints import MethodValue
    from .native_text_receiver_facts import builtin_text_receiver_kinds
    from .native_types import ListType,TupleSequenceType
    from .references import BuiltinIdentity
    if not(isinstance(parent,ast.Call)and isinstance(parent.func,ast.Attribute)and parent.func.attr=='join'
           and len(parent.args)==1 and parent.args[0]is node and not parent.keywords):return False
    if len(node.args)!=2 or node.keywords:return False
    for facts in analysis.scopes.values():
        mapped=facts.calls.get(unit.ordinal(node))
        call=facts.calls.get(unit.ordinal(parent))
        if call is None or mapped is None or call.identity.unknown or call.identity.unbound:continue
        # The ordinary join stream converts these sources with str(); other
        # element types keep the framed text-conversion protocol.
        function=mapped.positional[0]if mapped.positional else None
        if function is None or function.unknown or function.unbound or function.alternatives!=frozenset({BuiltinIdentity('str')}):return False
        source=facts.expressions.get(unit.ordinal(node.args[1]))
        if not(source in {'range','str'}or isinstance(source,(ListType,TupleSequenceType))and source.element in {'int','str'}):return False
        for identity in call.identity.alternatives:
            if not isinstance(identity,MethodValue)or identity.name!='join':return False
            if builtin_text_receiver_kinds(unit,facts,parent,identity)!={'str'}:return False
        return bool(call.identity.alternatives)
    return False


def requires_state(unit,analysis,*,integer="i64"):
    """Stored lazy values require typed state, not an immediate stream loop."""
    from .references import BuiltinIdentity
    nodes={unit.ordinal(node):node for node in ast.walk(unit.tree)}
    parents={id(child):parent for parent in ast.walk(unit.tree)for child in ast.iter_child_nodes(parent)}
    # Direct byte reversal and general range endpoints need the closed typed
    # provider; other immediate ordinary reverse streams retain their fast path.
    for facts in analysis.scopes.values():
        for site,call in facts.calls.items():
            if call.identity.unknown or call.identity.unbound or call.identity.alternatives!=frozenset({BuiltinIdentity("reversed")}):continue
            if len(call.positional)!=1 or call.keywords:continue
            node=nodes.get(site)
            if not isinstance(node,ast.Call)or len(node.args)!=1:continue
            from .native_range_capabilities import reverse_range_capability
            capability=reverse_range_capability(analysis,facts,unit.ordinal(node.args[0]),integer)
            if "bytes"in call.positional[0].alternatives or(capability.canonical_range and not capability.ordinary):return True
    direct={"list","tuple","sum","min","max","any","all","next","enumerate","zip"}
    from .native_stream_plans import _CONSUMERS
    identities={site:fact.identity for facts in analysis.scopes.values()for site,fact in facts.calls.items()}
    for site,fact in identities.items():
        if fact.unknown or fact.unbound or len(fact.alternatives)!=1:continue
        identity=next(iter(fact.alternatives))
        if identity not in (BuiltinIdentity("filter"),BuiltinIdentity("iter"),BuiltinIdentity("reversed"),BuiltinIdentity("map"),BuiltinIdentity("zip"),BuiltinIdentity("enumerate")):continue
        node=nodes.get(site);parent=parents.get(id(node))
        if identity==BuiltinIdentity("enumerate"):
            if (isinstance(parent,(ast.For,ast.comprehension))and parent.iter is node
                    and 1<=len(node.args)<=2 and not node.keywords):continue
            return True
        if (isinstance(parent,ast.Assign)and len(parent.targets)==1
                and isinstance(parent.targets[0],(ast.Tuple,ast.List))):
            from .native_iterator_selection import immediate_map_unpack
            if immediate_map_unpack(unit,analysis,node,identity):continue
        if isinstance(parent,ast.For)and parent.iter is node:continue
        if isinstance(parent,ast.comprehension)and parent.iter is node:continue
        if identity==BuiltinIdentity("zip")and isinstance(parent,ast.Assign)and len(parent.targets)==1 and isinstance(parent.targets[0],(ast.Tuple,ast.List)):continue
        if identity==BuiltinIdentity("map")and _immediate_text_join(unit,analysis,parent,node):continue
        if isinstance(parent,ast.Call):
            caller=identities.get(unit.ordinal(parent))
            if caller is not None and not caller.unknown and not caller.unbound and len(caller.alternatives)==1:
                target=next(iter(caller.alternatives))
                immediate=direct|set(_CONSUMERS)if identity==BuiltinIdentity("zip")else direct
                if isinstance(target,BuiltinIdentity)and target.name in immediate:continue
                from .native_stream_plans import _CONSUMERS
                from .native_iterator_selection import immediate_map_unpack
                if (isinstance(target,BuiltinIdentity)and target.name in _CONSUMERS
                        and immediate_map_unpack(unit,analysis,node,identity)):continue
        return True
    return False
