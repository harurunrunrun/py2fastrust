"""Original source generators compiled into concrete resumable Rust blocks.

Each source family has a typed frame and a source-specific resume function.
Only program counters are dispatched; all Python operations remain native Rust.
"""
import ast
from dataclasses import dataclass,field
from types import MethodType,SimpleNamespace

from .native_typed_continuations import Builder,Block


@dataclass
class SourceGenerator:
    yields:tuple
    record:object=None
    return_payloads:dict=field(default_factory=dict)
    explicit_raise:bool=False
    has_finally:bool=False


def reject_statement(node):
    from .native_classes import ClassUnsupported
    if isinstance(node,(ast.Try,ast.TryStar)):
        construct='try/finally or try/except statement';required='exception-handler and cleanup suspension state'
    elif isinstance(node,(ast.With,ast.AsyncWith)):
        construct='with statement';required='context-manager cleanup across suspension'
    elif isinstance(node,ast.Raise):
        construct='raise statement';required='explicit raised-exception and exception-chain state'
    elif isinstance(node,ast.Delete):
        construct='del statement of a name';required='suspended binding-deletion and ownership state'
    else:
        construct='nested class definition '+repr(node.name);required='retained class publication and namespace state'
    raise ClassUnsupported(node,'source generator '+construct+' requires '+required+'; that suspended control protocol is not implemented',operation='source generator '+construct,proof='source generator suspended control protocol')


def binding_delete(node):
    """del of a name changes frame bindings; item and attribute deletion do not."""
    return isinstance(node,ast.Delete)and not all(isinstance(target,(ast.Subscript,ast.Attribute))for target in node.targets)


def own_nodes(node):
    stack=list(reversed(node.body))
    while stack:
        current=stack.pop();yield current
        if isinstance(current,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)):
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(current))))


def _supported_finally(node):
    if not isinstance(node,ast.Try) or node.handlers or node.orelse or not node.finalbody:return False
    abrupt=(ast.Try,ast.TryStar,ast.Return,ast.Break,ast.Continue)
    if any(isinstance(item,abrupt) for item in own_nodes(node)):return False
    return not any(isinstance(child,(ast.Yield,ast.YieldFrom,ast.Await,*abrupt))
                   for statement in node.finalbody for child in ast.walk(statement))


def initialize(model,plan):
    if not isinstance(plan.node,ast.FunctionDef):return False
    yields=tuple(node for node in own_nodes(plan.node)if isinstance(node,(ast.Yield,ast.YieldFrom)))
    if not yields:return False
    from .native_classes import ClassUnsupported
    parents={id(child):node for node in own_nodes(plan.node)for child in ast.iter_child_nodes(node)}
    for node in yields:
        if isinstance(node,ast.YieldFrom) and not isinstance(parents.get(id(node)),ast.Expr):
            raise ClassUnsupported(node,"using yield from as an expression requires binding the delegate's exhaustion value; statement delegation over builtin lists is implemented",proof='delegated exhaustion value binding')
        if not isinstance(parents.get(id(node)),ast.Expr):
            raise ClassUnsupported(node,'a yield used as an expression requires send() values on resumption; only statement yields are implemented',proof='source generator send-result binding')
    body=tuple(own_nodes(plan.node))
    for node in body:
        if isinstance(node,(ast.Try,ast.TryStar)) and not _supported_finally(node):
            reject_statement(node)
        if isinstance(node,(ast.With,ast.AsyncWith,ast.ClassDef))or binding_delete(node):
            reject_statement(node)
    plan.source_generator=SourceGenerator(yields,explicit_raise=any(isinstance(node,ast.Raise) for node in body),
                                          has_finally=any(isinstance(node,ast.Try) for node in body))
    model.source_generators_used=True
    if hasattr(model,'iterators'):attach(model,plan)
    return True


def attach(model,plan):
    from .native_classes import Cell,merge
    from .native_types import EMPTY
    spec=plan.source_generator
    if spec.record is not None:return
    record=model.iterators._record(plan,plan.node,'source_generator')
    from .native_iterator_hints import ABSENT
    record.hint_protocol=ABSENT
    record.adapter=ADAPTER;record.generator_plan=plan;record.generator_model=model
    record.element=Cell(EMPTY)
    spec.record=record
    merge(plan.result,Cell(record.kind),plan.node)


def prepare(model):
    for plan in model.plans:
        if getattr(plan,'source_generator',None)is not None:attach(model,plan)


def analyze_yield(model,plan,node,environment):
    from .native_classes import Cell, ClassUnsupported, shape
    from .native_types import EmptyType, ListType, alternatives

    spec=getattr(plan,'source_generator',None)
    if spec is None:raise ClassUnsupported(node)
    value=Cell('none')if node.value is None else model.expression(plan,node.value,environment)
    model.exceptions.require(node)
    if isinstance(node, ast.YieldFrom):
        kind = shape(value)
        if isinstance(kind, EmptyType):
            return model.remember(plan, node, value)
        if kind is None and not model.final:
            return model.cell(plan, node, 'none')
        choices = alternatives(kind)
        if not choices or not all(isinstance(choice, ListType) for choice in choices):
            # Without send()/throw() on source generators and with the result
            # discarded, delegation yields exactly the delegate's items in order.
            _delegate_cleanup(node, kind)
            source = model.iterators.source(plan, node.value, value, ('generator_yield_from', id(node)), environment=environment)
            element = model.iterators.demand(plan, node.value, Cell(source), environment)
            model.iterators._contribute(spec.record.element, element, node)
            return model.cell(plan, node, 'none')
        if value.root().tag == 'list':
            model.iterators._contribute(spec.record.element, value.root().args[0], node)
        else:
            for choice in choices:
                model.iterators._contribute(spec.record.element, model.cell_for_kind(choice.element), node)
    else:
        model.iterators._contribute(spec.record.element,value,node)
    return model.cell(plan,node,'none')


def _delegate_cleanup(node, kind):
    """A delegate with finally blocks would need close() forwarding order."""
    from .native_classes import ClassUnsupported
    from .native_types import alternatives
    for choice in alternatives(kind):
        plan = getattr(getattr(choice, 'record', None), 'generator_plan', None)
        spec = getattr(plan, 'source_generator', None)
        if spec is not None and spec.has_finally:
            raise ClassUnsupported(node, 'yield from a source generator with finally blocks needs close() forwarding to the delegate; delegation without cleanup is implemented',
                                   types=(('delegate', kind),), proof='generator delegation cleanup order')


def analyze_return(model,plan,node,value):
    from .native_classes import shape
    from .native_exception_values import CLASSES
    from .native_types import EmptyType,alternatives

    returns=plan.source_generator.return_payloads
    kind=shape(value)
    if kind is None:return
    if any(part!='none'and not isinstance(part,EmptyType)for part in alternatives(kind)):
        returns[id(node)]=model.exceptions.construct(plan,node,CLASSES['StopIteration'],[value],[])
    else:returns.pop(id(node),None)


def _resume_type(emitter,record):
    from .native_classes import shape

    yielded='Option<'+emitter.rust_type(shape(record.element))+'>'
    # Completion carries a StopIteration separately from a body error handled by PEP 479.
    if record.generator_plan.source_generator.return_payloads:return 'ClassResult<'+yielded+'>'
    return yielded


def _complete(spec,value):
    return 'Ok('+value+')'if spec.return_payloads else value


def _emit_return(emitter,node,record):
    from .native_exception_values import ExceptionValue
    from .native_types import NullableType

    before,value=emitter.capture(emitter.expression(node.value))
    if isinstance(value.kind,NullableType):
        before+=f'if {value.code}.is_none(){{return Ok(Ok(None));}}'
    packed=emitter.model.exceptions.emit_construct(emitter,node,record,[value],[],ExceptionValue(record))
    setup,item=emitter.capture(packed)
    error=emitter.fresh()
    return (before+setup+f'let mut {error}=class_exception_raise({item.code}.payload.clone(),{item.code}.trace.clone(),'
            f'{node.lineno},{emitter.location_code()});{error}.origin_visible=false;class_exception_sync(&{error});'
            f'return Ok(Err({error}));')


def analyze_finally(model,plan,node,environment):
    from .native_classes import Environment
    model.exceptions.require(node)
    possible=Environment(environment)
    current=environment
    for statement in node.body:
        current=model.block(plan,[statement],current)
        if current is None:break
        possible=model.join(possible,current,node,'source_generator_cleanup_entry')
    result=model.block(plan,node.finalbody,possible)
    return result if current is not None else None


def owned_sources(model,plan):
    """Actual original sources plus canonical __iter__ result handles."""
    loops=[node for node in own_nodes(plan.node)if isinstance(node,ast.For)]
    values=[model.records.get((plan.index,id(node.iter)))for node in loops]
    values.extend(model.records.get((plan.index, id(node.value))) for node in plan.source_generator.yields
                  if isinstance(node, ast.YieldFrom))
    sites=getattr(model.iterators,'source_protocol_sites',{})
    keys={(plan.index,id(node))for node in loops}
    values.extend(site.callback.result for key,site in sites.items()if key[:2]in keys)
    return tuple(value for value in values if value is not None)


class Adapter:
    def owned(self,record):
        from .native_classes import shape
        plan=record.generator_plan
        # A suspended for-loop retains its evaluated iterable even when that
        # value has no Python local name (for example a global builtin cursor).
        # Its lifetime edges must participate before frame emission/validation.
        sources=owned_sources(record.generator_model,plan)
        return tuple(dict.fromkeys(shape(value)for value in (record.element,*plan.arguments.values(),
            *(value for values in plan.locals.values()for value in values),
            *sources)))

    def demand(self,registry,plan,node,record,environment,active):
        model=registry.model;callee=record.generator_plan
        model.activate_frame(plan,node,callee,environment)
        model.namespace.call_effects(plan,callee,environment)
        record.demands[(plan.index,id(node))]=True
        return record.element

    def may_call(self,registry,record,seen):return True

    def lifetime_edges(self,model,record,edges,targets):
        from .native_source_generator_environments import lifetime_edges
        lifetime_edges(model,record,edges)

    def fields(self,emitter,record):
        return 'frame:Option<ClassSourceGeneratorFrame_'+str(record.generator_plan.index)+'>,running:bool'

    @staticmethod
    def show(emitter, value, node, representation):
        from .native import _string
        plan = value.kind.record.generator_plan
        name = getattr(plan, 'qualified_name', plan.node.name)
        return ('format!("<generator object {} at 0x{:x}>",' + _string(name)
                + ',Rc::as_ptr(&(' + value.code + '))as usize)')

    def pull(self,registry,emitter,node,value,active):
        from .native_classes import Expression,shape
        from .native_iterator_stop_policy import callback_call,generator_exit
        record=value.kind.record
        handle,state,frame,outcome=(emitter.fresh()for _ in range(4))
        error=emitter.at('Err::<(),String>("ValueError: generator already executing".to_owned())',node)
        resumed=callback_call(emitter,'class_source_generator_resume_'+str(record.generator_plan.index)+'(frame)',record.generator_plan,node)
        spec=record.generator_plan.source_generator
        called='(||{Ok::<'+_resume_type(emitter,record)+',NativeError>('+resumed+')})()'
        absent=_complete(spec,'Ok(None)')
        suspended=_complete(spec,'Ok(Some(_))')
        propagate='??'if spec.return_payloads else'?'
        can_resume='&&'+frame+'.as_ref().is_some_and(|frame|frame.pc!=usize::MAX)' if spec.explicit_raise or spec.has_finally else ''
        code=('{let '+handle+'=('+value.code+').clone();let mut '+frame+'={'
              'let mut '+state+'='+handle+'.borrow_mut();if '+state+'.running{'+error+';}'
              +state+'.running=true;'+state+'.frame.take()};'
              'let '+outcome+'=match '+frame+'.as_mut(){Some(frame)=>'+called+',None=>'+absent+'};'
              '{let mut '+state+'='+handle+'.borrow_mut();'+state+'.running=false;'
              'if matches!(&'+outcome+','+suspended+')||(matches!(&'+outcome+',Err(_))&&!'+emitter.iterator_callback_context+can_resume+'){'+state+'.frame='+frame+';}}'
              +generator_exit(emitter,node,outcome)+propagate+'}')
        return Expression(code,shape(record.element))


ADAPTER=Adapter()


class GeneratorBuilder(Builder):
    def __init__(self,emitter):
        self.emitter=emitter;self.plan=emitter.plan
        self.cleanups=[]
        self.registry=SimpleNamespace(source=lambda plan:plan,omitted=lambda plan,node:
            emitter.model.reached_statements is not None and
            (plan.index,id(node))not in emitter.model.reached_statements)
        self.blocks=[Block()];self.current=0;self.temps={};self.extra={};self.overrides={};self.loops=[]
        self.arguments=[]
        self.control_loops={};self.branch_joins={};self.resume_states={0}
        slot=emitter.slot
        def framed_slot(instance,name,kind):return 'frame.'+slot(name,kind)
        emitter.slot=MethodType(framed_slot,emitter)
        from .native_classes import Expression,shape
        from .native_source_generator_environments import captured_parameter
        for index,name in enumerate(self.plan.runtime_parameters):
            if captured_parameter(emitter,name):continue
            kind=shape(self.plan.arguments[name]);stored=emitter.model.namespace.local_kind(self.plan,name)or kind
            place=emitter.slot(name,stored)[6:]
            self.arguments.append((place,emitter.coerce(Expression('class_argument_'+str(index),kind),stored,self.plan.node)))
        self.statements(self.plan.node.body)
        if self.current is not None:self.end(('stop',))

    def has_call(self,node):return False

    def condition(self,node):return self.emitter.condition(node).code

    def delegate_list(self, node):
        from .native_classes import Expression, shape
        from .native_types import EmptyType
        from .native_unions import project

        emitter = self.emitter
        source = emitter.expression(node.value)
        if isinstance(source.kind, EmptyType):
            self.emit('let _=' + source.code + ';')
            self.end(('stop',))
            return
        from .native_types import ListType, alternatives
        if not all(isinstance(choice, ListType) for choice in alternatives(source.kind)):
            self.delegate_iterator(node, source)
            return
        owner = 'delegated_list_' + str(len(self.extra))
        position = owner + '_position'
        self.extra[owner] = ('Option<' + emitter.rust_type(source.kind) + '>', 'None')
        self.extra[position] = ('usize', '0')
        self.emit(f'frame.{owner}=Some({source.code});frame.{position}=0;')
        head, after = self.new(), self.new()
        self.end(('jump', head))
        self.current = head
        wanted = shape(self.plan.source_generator.record.element)

        def pull(kind, code):
            captured, value = emitter.fresh(), emitter.fresh()
            item = emitter.coerce(Expression(value, kind.element), wanted, node)
            return (f'{{let {captured}=({code}).borrow().get(frame.{position}).cloned();'
                    f'{captured}.map(|{value}|{item})}}')

        retained = f'(*frame.{owner}.as_ref().expect("active yield from list"))'
        self.end(('delegate_list', project(source.kind, retained, pull), owner, position, after, node.lineno))
        self.resume_states.add(head)
        self.current = after

    def delegate_iterator(self, node, source):
        from .native_classes import ClassUnsupported, Expression, shape
        from .native_types import alternatives
        emitter = self.emitter
        if getattr(self.plan.source_generator.record, 'native_throw', False) and any(
                'generator' in str(getattr(getattr(kind, 'record', None), 'operation', '')) for kind in alternatives(source.kind)):
            # throw() and close() must reach the delegated generator's frame.
            raise ClassUnsupported(node, 'yield from a generator in a generator that is thrown into or closed needs throw() forwarding to the delegate; plain iteration is implemented',
                                   types=(('delegate', source.kind),), proof='generator delegation throw forwarding')
        original = emitter.model.records[self.plan.index, id(node.value)]
        kind = emitter.model.iterators.source(self.plan, node.value, original, ('generator_yield_from', id(node)))
        cursor = 'delegated_cursor_' + str(len(self.extra))
        self.extra[cursor] = ('Option<' + emitter.rust_type(kind) + '>', 'None')
        created = emitter.model.iterators.construct(emitter, node.value, source, kind=kind)
        self.emit('frame.' + cursor + '=Some(' + created.code + ');')
        head, after = self.new(), self.new()
        self.end(('jump', head))
        self.current = head
        pulled = emitter.model.iterators.pull(emitter, node.value, Expression('frame.' + cursor + '.as_ref().unwrap().clone()', kind),
                                              demand_node=node.value)
        value = emitter.fresh()
        item = emitter.coerce(Expression(value, pulled.kind), shape(self.plan.source_generator.record.element), node)
        self.end(('delegate_iterator', f'match {pulled.code}{{Some({value})=>Some({item}),None=>None}}', cursor, after, node.lineno))
        self.resume_states.add(head)
        self.current = after

    def statement(self,node):
        from .native_classes import Expression,shape,domain,ClassUnsupported
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.YieldFrom):
            self.delegate_list(node.value)
            return
        if isinstance(node,ast.Expr)and isinstance(node.value,ast.Yield):
            value=Expression('()','none')if node.value.value is None else self.emitter.expression(node.value.value)
            resume=self.new()
            self.end(('yield',self.emitter.coerce(value,shape(self.plan.source_generator.record.element),node),resume,node.lineno))
            self.resume_states.add(resume)
            self.current=resume;return
        if isinstance(node,ast.Return):
            payload=self.plan.source_generator.return_payloads.get(id(node))
            if payload is not None:self.end(('return_value',_emit_return(self.emitter,node,payload)))
            else:
                if node.value is not None and not isinstance(node.value,ast.Constant):
                    value=self.emitter.expression(node.value)
                    self.emit('let _='+value.code+';')
                self.end(('stop',))
            return
        if isinstance(node,ast.Raise):
            self.emit('frame.pc=usize::MAX;'+self.emitter.statement(node))
            self.end(('abort',));return
        if isinstance(node,ast.Try) and _supported_finally(node):
            index=len(self.cleanups)
            self.cleanups.append(node.finalbody)
            self.emit(f'frame.cleanup=Some({index});')
            self.statements(node.body)
            if self.current is not None:
                self.emit(f'class_source_generator_cleanup_{self.plan.index}(frame)?;')
            return
        if isinstance(node,(ast.If,ast.While)):
            entry=self.current
            super().statement(node)
            if isinstance(node,ast.If):self.branch_joins[entry]=self.current
            else:
                head=self.blocks[entry].end[1]
                branch=self.blocks[head].end
                self.control_loops[head]=(branch[2],branch[3],self.current,None)
            return
        if isinstance(node,ast.For):
            source=self.emitter.expression(node.iter)
            from .native_types import EmptyType,ListType
            if isinstance(source.kind,ListType)and isinstance(source.kind.element,EmptyType):
                self.emit('let _='+source.code+';')
                self.statements(node.orelse)
                return
            original=self.emitter.model.records[self.plan.index,id(node.iter)]
            from .native_source_iteration import has_protocol
            source_node=node if has_protocol(self.emitter.model,source.kind)else node.iter
            kind=self.emitter.model.iterators.source(self.plan,source_node,original,('generator_for',id(node)))
            cursor='cursor_'+str(len(self.extra));self.extra[cursor]=('Option<'+self.emitter.rust_type(kind)+'>','None')
            created=self.emitter.model.iterators.construct(self.emitter,source_node,source,kind=kind)
            self.emit('frame.'+cursor+'=Some('+created.code+');')
            head,body,otherwise,after=self.new(),self.new(),self.new(),self.new();self.end(('jump',head));self.current=head
            pulled=self.emitter.model.iterators.pull(self.emitter,node.iter,Expression('frame.'+cursor+'.as_ref().unwrap().clone()',kind),demand_node=node)
            item=self.emitter.fresh()
            self.emit('let '+item+'='+pulled.code+';')
            self.end(('for',item,self.emitter.assign(node.target,Expression('value',pulled.kind)),body,otherwise))
            self.loops.append((head,after));self.current=body;self.statements(node.body);self.loops.pop()
            if self.current is not None:self.end(('jump',head))
            self.current=otherwise;self.emit('frame.'+cursor+'=None;');self.statements(node.orelse)
            if self.current is not None:self.end(('jump',after))
            self.control_loops[head]=(body,otherwise,after,cursor)
            self.current=after;return
        if isinstance(node,ast.FunctionDef):
            self.emit(self.emitter.statement(node));return
        if isinstance(node,(ast.With,ast.AsyncWith,ast.Try,ast.TryStar,ast.ClassDef))or binding_delete(node):
            reject_statement(node)
        return super().statement(node)

    def declarations(self):
        from .native_local_storage import rust_type
        fields={name:'Option<'+rust_type(self.emitter,binding,kind)+'>'for(binding,kind),name in self.emitter.slots.items()}
        fields.update((name,'Option<'+self.emitter.rust_type(kind)+'>')for name,kind in self.temps.items())
        fields.update((name,kind)for name,(kind,_)in self.extra.items())
        initial={name:'None'for name in fields};initial.update((name,value)for name,(_,value)in self.extra.items())
        initial.update((name,'Some('+value+')')for name,value in self.arguments)
        return fields,initial

    def body(self):
        def render(index,stop=None,active=()):
            for head in reversed(active):
                if index==head:return "continue 'generator_loop_"+str(head)+';'
                if index==self.control_loops[head][2]:return "break 'generator_loop_"+str(head)+';'
            if index==stop:return ''
            block=self.blocks[index];end=block.end or('stop',);tag=end[0]
            if index in self.control_loops:
                body,otherwise,after,cursor=self.control_loops[index]
                label='generator_loop_'+str(index)
                if tag=='branch':condition='if '+end[1]+'{'+render(body,None,active+(index,))+'}else{'+render(otherwise,after,active)+"break '"+label+';}'
                else:condition='if let Some(value)='+end[1]+'{'+end[2]+render(body,None,active+(index,))+'}else{'+render(otherwise,after,active)+"break '"+label+';}'
                clear='frame.'+cursor+'=None;'if cursor else''
                return "'"+label+':loop{'+''.join(block.code)+condition+'}'+clear+render(after,stop,active)
            prefix=''.join(block.code)
            if tag=='jump':tail=render(end[1],stop,active)
            elif tag=='branch':
                join=self.branch_joins.get(index,stop)
                tail='if '+end[1]+'{'+render(end[2],join,active)+'}else{'+render(end[3],join,active)+'}'
                if join is not None and join!=stop:tail+=render(join,stop,active)
            elif tag=='yield':
                yielded=_complete(self.plan.source_generator,'Ok(Some(yielded))')
                trace='frame.throw_line='+str(end[3])+';' if getattr(self.plan.source_generator.record,'native_throw',False) else ''
                tail='let yielded='+end[1]+';frame.pc='+str(end[2])+';'+trace+'return '+yielded+';'
            elif tag == 'delegate_list':
                _, item, owner, position, after, line = end
                trace = f'frame.throw_line={line};' if getattr(self.plan.source_generator.record, 'native_throw', False) else ''
                yielded = _complete(self.plan.source_generator, 'Ok(Some(yielded))')
                tail = (f'if let Some(yielded)={item}{{frame.{position}+=1;frame.pc={index};{trace}'
                        f'return {yielded};}}frame.{owner}=None;' + render(after, stop, active))
            elif tag == 'delegate_iterator':
                _, item, cursor, after, line = end
                trace = f'frame.throw_line={line};' if getattr(self.plan.source_generator.record, 'native_throw', False) else ''
                yielded = _complete(self.plan.source_generator, 'Ok(Some(yielded))')
                tail = (f'if let Some(yielded)={item}{{frame.pc={index};{trace}'
                        f'return {yielded};}}frame.{cursor}=None;' + render(after, stop, active))
            elif tag=='return_value':tail=end[1]
            elif tag=='abort':tail=''
            else:tail='return '+_complete(self.plan.source_generator,'Ok(None)')+';'
            return prefix+tail
        return 'match frame.pc{'+','.join(str(index)+'=>{'+render(index)+'}'for index in sorted(self.resume_states))+',_=>unreachable!("source generator position")} '


def _loop_local_schema(model,plan,name,values,routed_cursors):
    """Certify obsolete unknown projections against every current loop store.

    Only compiler-unknown histories from an exclusively loop-bound local may
    defer to its solved ABI. All actual values and current producers must be
    complete and represented by that same slot; other histories stay strict.
    """
    from .native_classes import shape,domain
    from .native_class_globals import complete
    from .native_types import alternatives,join_types
    if model.unit is None or not any(shape(value)is None for value in values):return None
    stored=model.namespace.local_kind(plan,name)
    if not complete(stored):return None
    scope=model.lexical.scope(plan)
    writers=[row for row in model.unit.bindings if row.owner==scope and row.name==name
             and row.role not in {'load','parameter'}]
    if not writers or any(row.role!='store'for row in writers):return None
    targets={model.unit.ordinal(child):(child,node)for node in own_nodes(plan.node)if isinstance(node,ast.For)
             for child in ast.walk(node.target)if isinstance(child,ast.Name)and isinstance(child.ctx,ast.Store)}
    for row in writers:
        binding=targets.get(row.node)
        if binding is None:return None
        target,loop=binding
        if model.lexical.field_for(target)is not None:return None
        source=model.records.get((plan.index,id(loop.iter)))
        if source is None or not complete(shape(source)):return None
        from .native_source_generator_cursor_ownership import cursor as owned_cursor
        from .native_source_iteration import has_protocol
        kind=shape(source)
        if has_protocol(model,kind):
            # This is the original lexical loop's analyzed __iter__ site.
            # The loop frame retains its returned cursor, not the source object.
            kind=model.iterators.source(plan,loop,source,('generator_for',id(loop)))
            routed_cursors.add(kind)
        if any(domain(part)not in {'list','tuple','tuple_sequence','range','str','bytes','none','int','bool','int_bool','float'}
               and not owned_cursor(model,plan,part)for part in alternatives(kind)):return None
        current=model.records.get((plan.index,id(target)))
        if current is None:return None
        kind=shape(current)
        if not complete(kind)or join_types(stored,kind)!=stored:return None
    if name in plan.arguments:
        kind=shape(plan.arguments[name])
        if not complete(kind)or join_types(stored,kind)!=stored:return None
    for value in values:
        kind=shape(value)
        if kind is not None and(not complete(kind)or join_types(stored,kind)!=stored):return None
    return stored


def generate(emitter):
    spec=getattr(emitter.plan,'source_generator',None)
    if spec is None:return None
    from .native_classes import ClassUnsupported,shape,InstanceType
    from .native_class_calls import entry_result
    from .native_class_binding_contexts import parameter
    model=emitter.model;plan=emitter.plan;record=spec.record;record.emitted=True
    if not entry_result(model,plan):
        raise ClassUnsupported(plan.node,'source generator body calls require a resumable recursive call continuation; this generator slice supports bounded ordinary native calls',proof='source generator synchronous typed call region')
    from .native_types import ListType,TupleType,TupleSequenceType,NullableType,UnionType
    from .native_source_generator_cursor_ownership import owned_leaf
    def closed(kind):
        if owned_leaf(kind):return True
        if isinstance(kind,(ListType,TupleSequenceType)):return closed(kind.element)
        if isinstance(kind,TupleType):return all(closed(part)for part in kind.fields)
        if isinstance(kind,NullableType):return closed(kind.value)
        if isinstance(kind,UnionType):return all(closed(part)for part in kind.alternatives)
        if isinstance(kind,InstanceType):return kind.name not in model.gc_reaching_classes
        from .native_source_generator_cursor_ownership import cursor as owned_cursor
        return owned_cursor(model,plan,kind)
    from .native_primitive_parameter_places import borrowed_parameter
    from .native_scalar_constructor_data import receiver_type
    from .native_scalar_data_parameters import parameter_type
    for index,name in enumerate(plan.runtime_parameters):
        if (borrowed_parameter(model,plan,index,name,shape(plan.arguments[name]))
                or receiver_type(model,plan,name)is not None
                or parameter_type(model,plan,name)is not None):
            raise ClassUnsupported(plan.node,'source generator parameter '+repr(name)+' uses a borrowed native receiver; suspending that borrowed receiver requires an owned frame capture that is not implemented',proof='owned source generator receiver capture')
    retained=[shape(record.element),*(shape(value)for value in plan.arguments.values())]
    direct=list(retained)
    direct.extend(shape(value)for value in owned_sources(model,plan))
    from .native_source_generator_environments import retained_kinds
    retained.extend(retained_kinds(model,plan))
    routed_cursors=set()
    for name,values in plan.locals.items():
        stored=_loop_local_schema(model,plan,name,values,routed_cursors)
        local=[stored]if stored is not None else[shape(value)for value in values]
        retained.extend(local);direct.extend(local)
    for kind in retained:
        if not closed(kind):
            raise ClassUnsupported(plan.node,'this source generator retains a callable, iterator or object whose suspended lifetime/ownership is not implemented; the current frame supports builtin values, linked modules and owned shared instance handles',types=(('retained value',kind),),proof='owned source generator frame payload')
    from .native_source_generator_cursor_ownership import frame as owned_cursor_frame
    owned_cursor_frame(model,plan,(*retained,*routed_cursors),direct=direct)
    # All frame places remain owned across Rust calls and suspension. Never
    # retain temporary native borrows or an optimizer's stack-local Vec place.
    emitter.primitive_parameters={};emitter.readonly_owned_parameters={}
    emitter.owned_local_lists={};emitter.owned_matrices={};emitter.record_places={}
    from .native_source_generator_environments import prepare,frame_fields,factory_initialize,resume_initialize
    prepare(emitter)
    from .native_typed_continuations import Unproved
    try:builder=GeneratorBuilder(emitter)
    except Unproved as error:
        raise ClassUnsupported(plan.node,'this source generator body needs a suspension-aware lowering for one of its statements ('+str(error)+')',proof='source generator continuation block')from None
    fields,initial=builder.declarations()
    if spec.has_finally:
        fields['cleanup']='Option<usize>'
        initial['cleanup']='None'
    if getattr(record,'native_throw',False):
        fields['throw_line']='usize'
        initial['throw_line']=str(plan.node.lineno)
    frame_fields(emitter,fields,initial)
    context=parameter(model,plan)
    if context:
        fields['class_definition']='ClassClassRef';initial['class_definition']='class_defining_class.clone()'
    i=str(plan.index);name='ClassSourceGeneratorFrame_'+i
    layout='struct '+name+'{scope:ClassScope,pc:usize,'+','.join(key+':'+kind for key,kind in fields.items())+'}'
    params=','.join('class_argument_'+str(index)+':'+emitter.rust_type(shape(plan.arguments[key]))for index,key in enumerate(plan.runtime_parameters))
    signature='class_scope:ClassScope'+model.lexical.signature(plan)+context+(','+params if params else'')
    factory='fn '+emitter.function_name(plan)+'('+signature+')->ClassResult<ClassIterator_'+str(record.index)+'>{'+factory_initialize(emitter)+'Ok(Rc::new(RefCell::new(ClassIteratorState_'+str(record.index)+'{running:false,frame:Some('+name+'{scope:class_scope,pc:0,'+','.join(key+':'+value for key,value in initial.items())+'})}))) }'
    body=builder.body()
    captured='let class_defining_class=&frame.class_definition;'if context else''
    prefix='let class_scope=frame.scope.clone();'+captured+resume_initialize(emitter)
    result='ClassResult<'+_resume_type(emitter,record)+'>'
    cleanup=''
    if spec.has_finally:
        arms=''.join(f'Some({index})=>{{'+emitter.statements(statements)+'},'
                     for index,statements in enumerate(builder.cleanups))
        cleanup=('fn class_source_generator_cleanup_'+i+'(frame:&mut '+name+')->ClassResult<()>{'+prefix
                 +'match frame.cleanup.take(){'+arms+'None=>{},_=>unreachable!("source generator cleanup position")}Ok(())}')
        body=('let outcome=(||->'+result+'{'+body+'})();'
              +'match outcome{Err(previous)=>{frame.pc=usize::MAX;'
              +'match class_source_generator_cleanup_'+i+'(frame){'
              +'Ok(())=>Err(previous),Err(mut error)=>{class_exception_attach_context(&mut error,previous);Err(error)}}},'
              +'value=>value}')
    resume='fn class_source_generator_resume_'+i+'(frame:&mut '+name+')->'+result+'{'+prefix+body+'}'
    return '\n'.join(piece for piece in (layout,factory,cleanup,resume) if piece)
