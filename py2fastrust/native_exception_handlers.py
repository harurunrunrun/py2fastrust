"""Native try/except/else/finally regions on the framed path.

The protected body runs in a Rust closure (or async block) whose result keeps
normal completion, return, break, continue and the raised error apart. A raised
error is matched against canonical builtin exception classes by its Python
class name, including every builtin subclass. Handler, else and finally code
reuses the same flow encoding, so a later error retains its implicit context.
"""
import ast
import builtins
from dataclasses import dataclass


_TERMINATION=frozenset({'SystemExit','KeyboardInterrupt','GeneratorExit'})


def _classes():
    result={}
    for value in vars(builtins).values():
        if isinstance(value,type)and issubclass(value,BaseException):result[value.__name__]=value
    return result


_CLASSES=_classes()


def covered_names(name):
    """Builtin exception class names caught by an ``except name`` clause."""
    base=_CLASSES[name]
    names={other for other,value in _CLASSES.items()if issubclass(value,base)}
    if issubclass(ValueError,base):names.add('CycleError')
    if issubclass(ArithmeticError,base):names.update(('decimal.InvalidOperation','decimal.Overflow'))
    return frozenset(names)


@dataclass
class Handler:
    node: ast.ExceptHandler
    names: frozenset|None
    binding: object = None
    cleanup: bool = False


def _alias(model,item):
    """The builtin exception class a settled module alias names (``Failure = ValueError``).

    The alias is bound exactly once, by a top-level assignment from the
    unshadowed builtin class name that precedes the handler (or the handler is
    inside a function, which runs after the module statements that define it).
    """
    unit=getattr(model,'unit',None)
    if unit is None or not isinstance(item,ast.Name)or not hasattr(unit,'bindings'):return None
    stores=[binding for binding in unit.bindings if binding.name==item.id and binding.role!='load']
    if len(stores)!=1 or stores[0].owner!=0:return None
    for statement in unit.tree.body:
        if(isinstance(statement,ast.Assign)and len(statement.targets)==1 and isinstance(statement.targets[0],ast.Name)
                and statement.targets[0].id==item.id and isinstance(statement.value,ast.Name)and statement.value.id in _CLASSES):
            if any(binding.name==statement.value.id and binding.role!='load'for binding in unit.bindings):return None
            inside_function=any(isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))and any(child is item for child in ast.walk(node))
                                for node in ast.walk(unit.tree))
            if not inside_function and item.lineno<=statement.lineno:return None
            return statement.value.id
    return None


def _handler_names(model,plan,handler,environment,*,starred=False):
    from .native_classes import ClassUnsupported
    from .references import BuiltinIdentity,UnboundReference
    if handler.type is None:return None
    items=handler.type.elts if isinstance(handler.type,ast.Tuple)else[handler.type]
    names=set()
    from .native_user_exceptions import user_class,covered
    for item in items:
        user=user_class(model,plan,item)if isinstance(item,ast.Name)else None
        if user is not None:
            names|=covered(model,{user.name})
            continue
        reference=model.builtin_identity(plan,item,environment)if isinstance(item,ast.Name)else None
        canonical=isinstance(reference,BuiltinIdentity)or isinstance(reference,UnboundReference)and not reference.local
        spelling=model.display_name(reference.name)if canonical else _alias(model,item)
        if spelling not in _CLASSES:
            raise ClassUnsupported(item,'this except clause names a value that is not a proved canonical builtin exception class; matching user-defined or runtime-selected exception classes is not implemented',operation='exception handler type',proof='canonical builtin exception class identity')
        linker=getattr(model,'module_linker',None)
        if linker is not None and 'builtins'in linker.modules:
            key=model.unit.global_name('builtins',spelling)
            if key in model.namespace.incoming or key in model.namespace.active:
                raise ClassUnsupported(item,'this exception-class read may observe a modified builtins namespace; mutable exception-class matching is not implemented',proof='unmodified canonical exception class')
        if starred and spelling in {'BaseExceptionGroup','ExceptionGroup'}:
            raise ClassUnsupported(item,'except* matches contained exceptions; classes derived from BaseExceptionGroup require except',
                                   proof='valid starred exception match type')
        if spelling=='BaseException':return None
        if spelling in _TERMINATION:
            raise ClassUnsupported(item,'catching process termination or interruption needs native SystemExit/KeyboardInterrupt objects; only Exception subclasses are matched natively',operation='exception handler type',proof='native termination exception objects')
        names|=covered(model,covered_names(spelling))
    return frozenset(names-_TERMINATION)


def _finally_exits(statements,loop=False):
    """return/break/continue that leave a finally body (a loop or definition inside it keeps its own)."""
    for statement in statements:
        stack=[(statement,loop)]
        while stack:
            child,inside=stack.pop()
            if isinstance(child,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)):continue
            if isinstance(child,ast.Return)or isinstance(child,(ast.Break,ast.Continue))and not inside:
                yield child;continue
            if isinstance(child,(ast.For,ast.AsyncFor,ast.While)):
                # The loop body and else clause: break/continue in the body target this loop.
                stack.extend((item,True)for item in child.body)
                stack.extend((item,inside)for item in child.orelse)
                stack.extend((item,inside)for item in ast.iter_child_nodes(child)if item not in child.body and item not in child.orelse)
                continue
            stack.extend((item,inside)for item in ast.iter_child_nodes(child))


def analyze(model,plan,node,environment):
    """Return the continuation environment of one try statement."""
    from .native_classes import ClassUnsupported,Environment
    starred=isinstance(node,ast.TryStar)
    if starred:model.native_exception_groups_used=True
    for child in ast.walk(node):
        if isinstance(child,(ast.Yield,ast.YieldFrom,ast.Await)):
            raise ClassUnsupported(child,'a suspension inside a try statement needs a resumable protected region; that generator/coroutine frame layout is not implemented',proof='resumable exception-handler region')
    clear_bindings=plan.class_body is None
    bindings={handler:_binding_metadata(model,handler,clear_bindings) for handler in node.handlers if handler.name is not None}
    for child in _finally_exits(node.finalbody):
        raise ClassUnsupported(child,'control transfer from a finally clause discards the pending exception or result; that override is not implemented',proof='finally-clause control override')
    model.exceptions.require(node)
    model.native_exception_handlers_used=True
    states=[Environment(environment)]
    current=environment
    for statement in node.body:
        current=model.block(plan,[statement],current)
        if current is None:break
        states.append(Environment(current))
    normal=model.block(plan,node.orelse,current)if current is not None and node.orelse else current
    exceptional=None
    for state in states:exceptional=model.join(exceptional,state,node,'exception_handler_entry')
    handlers=[];outcome=normal;handler_entry=exceptional
    for handler in node.handlers:
        if starred:
            for child in _finally_exits(handler.body):
                raise ClassUnsupported(child,'return, break and continue cannot leave an except* clause',
                                       proof='valid starred exception handler control flow')
        names=_handler_names(model,plan,handler,handler_entry,starred=starred)
        if names is None and getattr(model,'native_exit_used',False):
            raise ClassUnsupported(handler,'this catch-all handler would also catch SystemExit raised by exit(); native termination exception objects are not implemented',proof='native SystemExit matching')
        entry=Environment(handler_entry)
        binding=None
        cleanup=False
        if handler.name is not None:
            metadata,outside=bindings[handler]
            cleanup=clear_bindings and (outside or model.namespace.globals_observed
                                        or model.lexical.field_for(handler) is not None)
            binding='str'
            from .native_special_exceptions import live_text, possible_names
            live_payload = any(live_text(record) and (names is None or possible_names(record).intersection(names))
                               for record in model.exceptions.records)
            if metadata or live_payload:
                from .native_caught_exceptions import CaughtException
                binding=CaughtException(model.unit.ordinal(handler),frozenset({'ExceptionGroup'})if starred else names)
                model.native_caught_exceptions_used=True
            model.bind_name(plan,handler,model.cell(plan,handler,binding),entry)
        if cleanup:
            # Plan the removal even when the body always returns or raises.
            _clear_binding(model,plan,handler,Environment(entry))
        if starred:
            active=entry
            for statement in handler.body:
                active=model.block(plan,[statement],active)
                if active is None:break
                state=Environment(active)
                if cleanup:_clear_binding(model,plan,handler,state)
                handler_entry=model.join(handler_entry,state,node,'starred_handler_effects')
            finished=active
        else:
            finished=model.block(plan,handler.body,entry)
        if cleanup and finished is not None:
            _clear_binding(model,plan,handler,finished)
        handlers.append(Handler(handler,names,binding,cleanup))
        outcome=model.join(outcome,finished,node,'exception_handler_exit')
    if starred:
        outcome=model.join(outcome,handler_entry,node,'starred_handler_exit')
    if node.finalbody:
        # The single finally body runs after normal completion, handlers and
        # every propagating exit, so it is analyzed for all of those entries.
        entry=model.join(outcome,exceptional,node,'finally_entry')
        finished=model.block(plan,node.finalbody,entry)
        outcome=None if outcome is None or finished is None else finished
    sites=getattr(model,'native_exception_handler_sites',None)
    if sites is None:sites=model.native_exception_handler_sites={}
    sites[(plan.index,id(node))]=handlers
    return outcome


def _clear_binding(model,plan,handler,environment):
    if not model.lexical.delete(plan,handler,environment):
        model.namespace.clear_binding(plan,handler,environment)


def _region(emitter,code,result_type):
    # Rust may not see every abrupt native call as diverging, so the region
    # always ends with normal completion; the crate allows unreachable code.
    from .native_class_calls import synchronous,body_synchronous
    body=code+'Ok(ClassWithFlow::Normal)'
    flow=f'ClassResult<ClassWithFlow<{result_type}>>'
    if body_synchronous(emitter.model,emitter.plan):return f'(||->{flow}{{{body}}})()'
    return f'(async{{{body}}}).await'


def _protected(emitter,statements,result_type,bind=None,active=None):
    boundaries=getattr(emitter,'context_flow_boundaries',None)
    if boundaries is None:boundaries=emitter.context_flow_boundaries=[]
    boundaries.append(len(emitter.loops))
    # The except clause's caught error: a bare raise inside re-raises it.
    exceptions=getattr(emitter,'active_exceptions',None)
    if exceptions is None:exceptions=emitter.active_exceptions=[]
    if active is not None:exceptions.append(active)
    try:
        code=''
        if bind is not None:
            # str(error): the message after "Name: ", or empty without arguments.
            from .native_classes import Expression
            handler,error=bind
            if handler.binding=='str':
                text=('NativeText::from(match '+error+'.message.find(": "){Some(index)=>'+error+'.message[index+2..].to_owned(),None=>String::new()})')
                value=Expression(text,'str')
            else:
                value=Expression('Rc::new('+error+'.clone())',handler.binding)
            code=emitter.assign_name(handler.node,value)
        code+=emitter.statements(statements)
    finally:
        boundaries.pop()
        if active is not None:exceptions.pop()
    region=_region(emitter,code,result_type)
    if bind is None or not bind[0].cleanup:return region
    target=bind[0].node
    cleanup=emitter.model.lexical.emit_delete(emitter,target,checked=False)
    if cleanup is None:
        from .native_class_globals import delete
        cleanup=delete(emitter,target,checked=False)
    outcome=emitter.fresh()
    return '{let '+outcome+'='+region+';'+cleanup+outcome+'}'


def _match(error,names):
    if names is None:return 'true'
    if not names:return 'false'
    return f'matches!({error}.message.split(\':\').next().unwrap_or(""),'+'|'.join('"'+name+'"'for name in sorted(names))+')'


def emit(emitter,node):
    from .native_classes import shape
    from .native_context_managers import _return_value,_loop_transfer
    handlers=emitter.model.native_exception_handler_sites[(emitter.plan.index,id(node))]
    result_type=emitter.rust_type(shape(emitter.plan.result))
    flow=f'ClassResult<ClassWithFlow<{result_type}>>'
    attach='class_exception_attach_context'
    outcome,error,previous,raised,value=(emitter.fresh()for _ in range(5))
    lines=[f'let {outcome}:{flow}={_protected(emitter,node.body,result_type)};']
    orelse=(_protected(emitter,node.orelse,result_type)
            if node.orelse else'Ok(ClassWithFlow::Normal)')
    if isinstance(node,ast.TryStar):
        from .native_exception_groups import emit_dispatch
        dispatch=emit_dispatch(emitter,node,error,handlers,result_type)
    else:
        branches=[]
        for handler in handlers:
            region=_protected(emitter,handler.node.body,result_type,
                              bind=None if handler.node.name is None else(handler,previous),active=previous)
            branches.append(f'if {_match(error,handler.names)}{{let {previous}={error};match {region}{{Err(mut {raised})=>{{if !class_exception_same_error(&{raised},&{previous}){{{attach}(&mut {raised},{previous});}}Err({raised})}},{value}=>{value}}}}}')
        dispatch='else '.join(branches+[f'{{Err({error})}}'])if branches else f'Err({error})'
    lines.append(f'let {outcome}:{flow}=match {outcome}{{Ok(ClassWithFlow::Normal)=>{orelse},Ok({value})=>Ok({value}),Err({error})=>{dispatch}}};')
    if node.finalbody:
        final=emitter.fresh()
        region=_protected(emitter,node.finalbody,result_type)
        lines.append(f'let {final}:{flow}={region};')
        lines.append(f'let {outcome}:{flow}=match {final}{{Ok(_)=>{outcome},Err(mut {raised})=>{{if let Err({previous})={outcome}{{{attach}(&mut {raised},{previous});}}Err({raised})}}}};')
    lines.append(f'match {outcome}{{Ok(ClassWithFlow::Normal)=>(),Ok(ClassWithFlow::Return({value}))=>{_return_value(emitter,value)},'
                 f'Ok(ClassWithFlow::Break)=>{_loop_transfer(emitter,False)},Ok(ClassWithFlow::Continue)=>{_loop_transfer(emitter,True)},'
                 f'Err({error})=>return Err({error})}}')
    return '{'+''.join(lines)+'}'


def runtime(model):
    if not getattr(model,'native_exception_handlers_used',False)or model.context_managers.used:return ''
    return 'enum ClassWithFlow<T>{Normal,Return(T),Break,Continue}\n'


def _binding_metadata(model,handler,clear_bindings):
    """Return whether the handler needs metadata from the caught error.

    Inside a handler the binding supports text and registered metadata reads.
    Ordinary module and lexical bindings can also be observed outside it
    because the protected region clears the binding on each exit.
    """
    from .native_classes import ClassUnsupported
    unit=model.unit
    try:key=unit.name_for(handler)
    except KeyError:key=None
    reason=None
    metadata=False
    outside=False
    def bound_here(other):
        if not isinstance(other,ast.ExceptHandler)or other.name is None:return False
        try:return unit.name_for(other)==key
        except KeyError:return False
    handlers=[other for other in ast.walk(model.tree)if key is not None and bound_here(other)]
    handler_ids={id(other) for other in handlers}
    inside=set()
    for other in handlers:
        body={id(child)for statement in other.body for child in ast.walk(statement)}
        if any(id(nested)in body for nested in handlers):reason='a nested handler rebinds the name'
        inside|=body
    parents={}
    for parent in ast.walk(model.tree):
        for child in ast.iter_child_nodes(parent):parents[id(child)]=parent
    for item in ast.walk(model.tree):
        if reason is not None:break
        if not isinstance(item,ast.Name)or key is None:continue
        try:resolved=unit.name_for(item)
        except KeyError:continue
        if resolved!=key:continue
        parent=parents.get(id(item))
        if id(item)not in inside:
            if clear_bindings:
                outside|=isinstance(item.ctx,ast.Load)
                continue
            reason='the class namespace name is used outside its handler';break
        if not isinstance(item.ctx,ast.Load):reason='the name is rebound inside its handler';break
        printed=(isinstance(parent,ast.Call)and isinstance(parent.func,ast.Name)and parent.func.id=='print'and item in parent.args)
        converted=(isinstance(parent,ast.Call)and isinstance(parent.func,ast.Name)and parent.func.id=='str'and parent.args==[item]and not parent.keywords)
        formatted=isinstance(parent,ast.FormattedValue)and parent.conversion in(-1,115)and parent.format_spec is None
        attr=(isinstance(parent,ast.Attribute)and parent.value is item and isinstance(parent.ctx,ast.Load)
              and (parent.attr=='__suppress_context__' or not parent.attr.startswith('__')))
        if attr:
            scope=parents.get(id(parent))
            while scope is not None and id(scope) not in handler_ids:
                if isinstance(scope,(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda,ast.ClassDef,ast.GeneratorExp)):
                    reason='a nested scope can observe the implicit deletion of the handler binding'
                    break
                scope=parents.get(id(scope))
            if reason is not None:break
        metadata|=attr
        if not(printed or converted or formatted or attr):reason='the caught object has an unsupported object or attribute use';break
    if key is None:reason='the handler name has no resolved binding'
    if reason is not None:
        raise ClassUnsupported(handler,'binding the caught exception object supports text, args, __suppress_context__ and proved source field reads within its handler; '+reason,
                               operation='exception handler name binding',proof='caught exception object')
    return metadata,outside
