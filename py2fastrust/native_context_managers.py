"""Typed source context managers and native control-flow cleanup regions."""
import ast
from dataclasses import dataclass

from .call_semantics import Argument,CallArguments,CallBindingError


@dataclass(frozen=True)
class ErasedContextArgument:
    _native_kind_tag='erased_context_argument'
    _native_erased_argument=True
    _native_reference_cloneable=True
    _native_stored_reference=True


ERASED=ErasedContextArgument()


@dataclass
class ContextItem:
    original:object
    manager:object
    owner:object=None
    enter_member:object=None
    exit_member:object=None
    builtin:object=None
    enter_site:object=None
    exit_site:object=None
    can_suppress:bool=True
    choices:tuple=()
    entry_value:object=None
    observed:frozenset=frozenset()
    exit_inputs:tuple=()


def _local_name(model,plan,node):
    if not isinstance(node,ast.Name):return None
    scope=model.unit.scope_for(plan.node)
    binding=model.unit.binding_for(node)
    if (scope.kind=='function'and binding is not None and binding.owner==scope.ordinal
            and model.lexical.field_for(node) is None):
        return model.resolved_name(plan,node)
    return None


def _infallible_body(model,plan,statements,environment):
    """Prove nonraising control transfers through inert expressions and local stores."""
    bound=set(environment.definite)
    possible=set(environment)

    def value(expression):
        if expression is None or isinstance(expression,ast.Constant):return True
        if isinstance(expression,ast.Tuple):return all(value(item)for item in expression.elts)
        return _local_name(model,plan,expression) in bound

    for statement in statements:
        if isinstance(statement,ast.Return):return value(statement.value)
        if isinstance(statement,(ast.Break,ast.Continue)):return True
        if isinstance(statement,(ast.Pass,ast.Global,ast.Nonlocal)):continue
        if isinstance(statement,ast.Expr)and value(statement.value):continue
        if isinstance(statement,ast.Assign)and value(statement.value):
            names=[_local_name(model,plan,target)for target in statement.targets]
            # Replacing an old value can run its finalizer before later reads.
            if None not in names and possible.isdisjoint(names):
                bound.update(names)
                possible.update(names)
                continue
        return False
    return True


def _may_suppress(model,method,kind):
    if kind=='none':return False
    if kind!='bool':return True
    from .native_lexical_cells import own_return_values
    return any(value is not None and not(isinstance(value,ast.Constant)and value.value is False)
               for value in own_return_values(model.unit,method.node))


class ContextManagers:
    def __init__(self,model):
        self.model=model
        self.sites={}
        from .native_callback_effects import register
        register(model,self.may_call)

    def may_call(self,plan,node):
        return any(record.builtin is None for record in self.sites.get((plan.index,id(node)),()))

    @property
    def used(self):return bool(self.sites)

    def _exception_parameters(self,method,node):
        from .native_context_exceptions import observed_arguments
        arguments=CallArguments(tuple(Argument(node.context_expr)for _ in range(3)),())
        try:binding=method.signature.plan(arguments,implicit_count=1,allow_variadic=True)
        except CallBindingError:return frozenset()
        return frozenset(observed_arguments(self.model,method,binding))

    def _exit_inputs(self,record,may_raise):
        from .native_context_exceptions import analyze_inputs
        record.exit_inputs=analyze_inputs(self.model,record.original,record.observed,may_raise)
        return [record.manager]+[self.model.cell_for_kind(kind)for kind in record.exit_inputs]

    def _item(self,plan,item,environment):
        from .native_classes import Cell,ClassUnsupported,InstanceType,shape
        from .native_types import alternatives
        manager=self.model.expression(plan,item.context_expr,environment)
        kind=shape(manager)
        if kind is None and not self.model.final:return None
        from .native_contextlib import ManagerType
        if isinstance(kind,ManagerType):
            if shape(kind.record.entry) is None and not self.model.final:return None
            return ContextItem(item,manager,builtin=kind)
        choices=alternatives(kind)
        if not all(isinstance(choice,InstanceType)for choice in choices):
            raise ClassUnsupported(item.context_expr,"this with item needs a known source-instance context protocol or a supported builtin manager; one or more manager types have no compatible adapter",types=(("manager",kind),),proof="native source context-manager special-method lookup")
        if isinstance(kind,InstanceType):
            return self._source_item(item,manager,kind)
        return ContextItem(item,manager,choices=tuple(self._source_item(item,Cell('object',(choice.name,)),choice)
                                                      for choice in choices))

    def _source_item(self,item,manager,kind):
        from .native_classes import ClassUnsupported

        registry=getattr(self.model,'class_namespaces',None)
        if registry is None:raise ClassUnsupported(item.context_expr,"source context managers require the retained class namespace and method-function carriers",proof="context-manager retained class identity")
        owner=self.model.classes[kind.name]
        members=[]
        for name in ('__enter__','__exit__'):
            method=owner.methods.get(name)
            if method is None:
                raise ClassUnsupported(item.context_expr,"source class "+repr(owner.node.name)+" has no registered "+name+" method; this manager's Python protocol error adapter is not implemented",proof="complete context-manager special methods")
            member=registry.member(owner,name)
            if member.descriptor!='function':
                raise ClassUnsupported(item.context_expr,"this context-manager special method is a nonfunction descriptor; descriptor-aware implicit special-method calls are not implemented",proof="context-manager special-method descriptor binding")
            registry.observe_method(member,item.context_expr)
            members.append(member)
        observed=self._exception_parameters(members[1].plan,item)
        return ContextItem(item,manager,owner,*members,observed=observed)

    def _enter_choice(self,plan,node,record,index,environment):
        from .native_classes import Cell,Environment
        from .native_aot_callables import analyze_values

        entered=self.model.cell(plan,record.original.context_expr,identity=('with_entry_value',index))
        arguments=CallArguments((Argument(record.original.context_expr),),())
        joined=None
        for choice in record.choices:
            branch=Environment(environment)
            identity=('context_enter',index,choice.owner.index)
            choice.enter_site=analyze_values(self.model.callable_cells,plan,node,choice.enter_member.function_cell,
                                             arguments,[choice.manager],[],branch,identity=identity)
            self.model.contribute(entered,choice.enter_site.result,record.original.context_expr)
            joined=self.model.join(joined,branch,node,'with_entry_alternatives')
        self.model.replace_environment(environment,joined)
        record.entry_value=entered
        return entered

    def _exit_choice(self,plan,node,record,index,normal,entry,may_raise):
        from .native_classes import ClassUnsupported,Environment,shape
        from .native_aot_callables import analyze_values
        from .native_guard_flow import AnalysisPending
        from .native_source_lengths import analyze_truth

        context=record.original.context_expr
        arguments=CallArguments(tuple(Argument(context)for _ in range(4)),())
        joined=None
        for choice in record.choices:
            effect=Environment(normal if normal is not None else entry)
            identity=('context_exit',index,choice.owner.index)
            choice.exit_site=analyze_values(self.model.callable_cells,plan,node,choice.exit_member.function_cell,
                                            arguments,self._exit_inputs(choice,may_raise),[],effect,
                                            identity=identity)
            kind=shape(choice.exit_site.result)
            if kind is None:
                if not self.model.final:raise AnalysisPending()
                raise ClassUnsupported(context,'the selected context manager __exit__ result remains unresolved',
                                       proof='resolved context-manager exit result')
            choice.can_suppress=may_raise and _may_suppress(self.model,choice.exit_member.plan,kind)
            continuation=effect if normal is not None else None
            if choice.can_suppress:
                suppressed=Environment(entry)
                self.model.namespace.call_effects(plan,choice.exit_member.plan,suppressed)
                analyze_truth(self.model,plan,context,choice.exit_site.result,suppressed,
                              identity=('context_exit_truth',index,choice.owner.index))
                continuation=self.model.join(continuation,suppressed,node,'with_exception_suppression')
            joined=self.model.join(joined,continuation,node,'with_exit_alternatives')
        record.can_suppress=any(choice.can_suppress for choice in record.choices)
        return joined

    def analyze(self,plan,node,environment):
        from .native_classes import Environment,shape
        from .native_aot_callables import analyze_values
        records=[]
        self.sites[(plan.index,id(node))]=records
        def descend(index,current):
            item=node.items[index]
            record=self._item(plan,item,current)
            if record is None:
                from .native_guard_flow import AnalysisPending
                raise AnalysisPending()
            records.append(record)
            if record.choices:
                entered=self._enter_choice(plan,node,record,index,current)
            elif record.builtin is None:
                enter_arguments=CallArguments((Argument(item.context_expr),),())
                record.enter_site=analyze_values(self.model.callable_cells,plan,node,record.enter_member.function_cell,enter_arguments,[record.manager],[],current,identity=('context_enter',index))
                entered=record.enter_site.result
            else:
                entered=record.builtin.record.entry
            entry=Environment(current)
            if item.optional_vars is not None:self.model.target(plan,item.optional_vars,entered,current)
            nested=index+1<len(node.items)
            bound_target=_local_name(self.model,plan,item.optional_vars)
            target_may_raise=item.optional_vars is not None and (bound_target is None or bound_target in entry)
            may_raise=nested or target_may_raise or not _infallible_body(self.model,plan,node.body,current)
            normal=descend(index+1,current)if nested else self.model.block(plan,node.body,current)
            if record.choices:
                return self._exit_choice(plan,node,record,index,normal,entry,may_raise)
            if record.builtin is not None:
                record.can_suppress=may_raise and bool(record.builtin.record.kinds)
                return self.model.join(normal,entry,node,'with_exception_suppression') if record.can_suppress else normal
            exit_arguments=CallArguments(tuple(Argument(item.context_expr)for _ in range(4)),())
            effect=Environment(normal if normal is not None else entry)
            record.exit_site=analyze_values(self.model.callable_cells,plan,node,record.exit_member.function_cell,exit_arguments,self._exit_inputs(record,may_raise),[],effect,identity=('context_exit',index))
            exit_kind=shape(record.exit_site.result)
            if exit_kind is None:
                from .native_guard_flow import AnalysisPending
                if not self.model.final:raise AnalysisPending()
                from .native_classes import ClassUnsupported
                raise ClassUnsupported(item.context_expr,'the context manager __exit__ result is unresolved, so its exception-suppression behavior has no native control-flow representation',proof='resolved context-manager exit result')
            record.can_suppress=may_raise and _may_suppress(self.model,record.exit_member.plan,exit_kind)
            if not record.can_suppress:return effect if normal is not None else None
            # An exceptional exit tests the __exit__ result's truth (a source __bool__/__len__ may run).
            from .native_source_lengths import analyze_truth
            suppressed=Environment(entry)
            analyze_truth(self.model,plan,item.context_expr,record.exit_site.result,suppressed,identity=('context_exit_truth',index))
            continuation=self.model.join(normal,suppressed,node,'with_exception_suppression')
            # The cleanup call can mutate shared/module bindings on either path.
            self.model.namespace.call_effects(plan,record.exit_member.plan,continuation)
            return continuation
        return descend(0,environment)

    def _functions(self,emitter,node,record,manager):
        from .native_classes import Expression
        from .native_module_linking import ClassReferenceType

        reference=emitter.fresh()
        setup=f'let {reference}={{{manager.code}.borrow().class_definition.clone()}};'
        class_reference=Expression(reference,ClassReferenceType(record.owner.index))
        registry=self.model.class_namespaces
        # Preserve the selected exit function before invoking the enter function.
        before,exit_function=emitter.capture(registry.emit_get(emitter,node,class_reference,record.exit_member))
        setup+=before
        before,enter_function=emitter.capture(registry.emit_get(emitter,node,class_reference,record.enter_member))
        return setup+before,enter_function,exit_function

    def _emit_enter_choice(self,emitter,node,record,manager):
        from .native_aot_callables import emit_values
        from .native_classes import Expression,shape
        from .native_unions import project

        context=record.original.context_expr
        active_type,active,entered=(emitter.fresh()for _ in range(3))
        wanted=shape(record.entry_value)
        selected={shape(choice.manager):(number,choice)for number,choice in enumerate(record.choices)}
        fields=[]
        def enter(kind,code):
            number,choice=selected[kind]
            before,value=emitter.capture(Expression(f'({code}).clone()',kind))
            setup,enter_function,exit_function=self._functions(emitter,node,choice,value)
            fields.append(f'V{number}({emitter.rust_type(kind)},{emitter.rust_type(exit_function.kind)})')
            result=emit_values(emitter,node,choice.enter_site,enter_function,
                               [Expression(value.code+'.clone()',kind)],[],shape(choice.enter_site.result),
                               source_call_location=context)
            value_code=emitter.coerce(result,wanted,context)
            return '{'+before+setup+f'({value_code},{active_type}::V{number}({value.code},{exit_function.code}))'+'}'
        selected_entry=project(manager.kind,manager.code,enter)
        setup=f'enum {active_type}{{'+','.join(fields)+f'}}let ({entered},{active})={selected_entry};'
        return setup,Expression(entered,wanted),active_type,active

    def _emit_exit_choice(self,emitter,node,record,index,outcome,active_type,active):
        from .native_aot_callables import emit_values
        from .native_class_calls import body_synchronous
        from .native_classes import Expression,shape
        from .native_statement_lifetimes import unbraced_expression
        from .native_context_exceptions import emit_inputs

        context=record.original.context_expr
        arms=[]
        for number,choice in enumerate(record.choices):
            manager,function=(emitter.fresh()for _ in range(2))
            receiver=Expression(manager,shape(choice.manager))
            callee=Expression(function,shape(choice.exit_member.function_cell))
            input_setup,inputs=emit_inputs(emitter,context,choice.exit_inputs,outcome)
            exited=emit_values(emitter,node,choice.exit_site,callee,[receiver]+inputs,
                               [],shape(choice.exit_site.result),source_call_location=context)
            if choice.can_suppress:
                before,value=emitter.capture(exited)
                identity=('context_exit_truth',index,choice.owner.index)
                truth=emitter.truth(value,context,identity=identity)
                decision='Ok('+outcome+'.is_err()&&('+unbraced_expression(truth)+'))'
            else:
                before='let _='+exited.code+';'
                decision='Ok(false)'
            arms.append(f'{active_type}::V{number}({manager},{function})=>{{{input_setup}{before}{decision}}}')
        body=f'match {active}{{'+','.join(arms)+'}'
        if body_synchronous(self.model,emitter.plan):
            checked=f'(||->ClassResult<bool>{{{body}}})()'
        else:
            checked=f'(async{{{body}}}).await'
        suppress,error,previous=(emitter.fresh()for _ in range(3))
        setup=(f'let {suppress}=match {checked}{{Ok(value)=>value,Err(mut {error})=>{{'
               f'if let Err({previous})={outcome}{{class_with_attach_context(&mut {error},{previous});}}'
               f'return Err({error});}}}};')
        return setup,suppress

    def emit(self,emitter,node):
        from .native_classes import Expression,shape
        from .native_aot_callables import emit_values
        from .native_class_calls import body_synchronous
        records=self.sites[(emitter.plan.index,id(node))]
        result_kind=shape(emitter.plan.result)
        result_type=emitter.rust_type(result_kind)
        def emit_item(index):
            record=records[index];item=record.original
            setup,manager=emitter.capture(emitter.expression(item.context_expr))
            if record.choices:
                before,entered,active_type,active=self._emit_enter_choice(emitter,node,record,manager)
                setup+=before
                producer=None
            elif record.builtin is not None:
                from .native_contextlib import enter
                producer=None
                entered=enter(manager)
            else:
                before,enter_function,exit_function=self._functions(emitter,node,record,manager)
                setup+=before
                retained_manager=Expression(manager.code+".clone()",manager.kind)
                state=getattr(self.model,'source_state',None)
                producer=None if state is None else state.bridges.get((emitter.plan.index,id(node)))
                witness=emitter.fresh()if producer is not None else None
                previous_request=getattr(emitter,'source_state_enter_request',None)
                if producer is not None:
                    setup+='let '+witness+':'+emitter.rust_type(producer.slot.kind)+';'
                    emitter.source_state_enter_request=producer,witness
                try:
                    entered=emit_values(emitter,node,record.enter_site,enter_function,[retained_manager],[],shape(record.enter_site.result),source_call_location=item.context_expr)
                finally:
                    emitter.source_state_enter_request=previous_request
            before,value=emitter.capture(entered);setup+=before
            boundaries=getattr(emitter,'context_flow_boundaries',None)
            if boundaries is None:boundaries=emitter.context_flow_boundaries=[]
            depth=len(emitter.loops)
            boundaries.append(depth)
            previous_state=getattr(emitter,'source_state_active',None)
            if producer is not None:
                emitter.source_state_active=(state.modes['with',emitter.plan.index,id(node)],{producer.slot.key:witness})
            try:
                body=emitter.assign(item.optional_vars,value)if item.optional_vars is not None else ''
                body+=emit_item(index+1)if index+1<len(records)else emitter.statements(node.body)
            finally:
                emitter.source_state_active=previous_state
            boundaries.pop()
            outcome=emitter.fresh();cleanup=emitter.fresh();exit_value=emitter.fresh()if record.can_suppress else '_'
            body+='Ok(ClassWithFlow::Normal)'
            if body_synchronous(self.model,emitter.plan):
                region=f'(||->ClassResult<ClassWithFlow<{result_type}>>{{{body}}})()'
            else:region=f'(async{{{body}}}).await'
            setup+=f'let {outcome}:ClassResult<ClassWithFlow<{result_type}>>={region};'
            if record.choices:
                before,suppressed=self._emit_exit_choice(emitter,node,record,index,outcome,active_type,active)
                setup+=before
            elif record.builtin is None:
                from .native_context_exceptions import emit_inputs
                input_setup,inputs=emit_inputs(emitter,item.context_expr,record.exit_inputs,outcome)
                exited=emit_values(emitter,node,record.exit_site,exit_function,[retained_manager]+inputs,[],shape(record.exit_site.result),source_call_location=item.context_expr)
                cleanup_body=input_setup+'Ok('+exited.code+')'
                if body_synchronous(self.model,emitter.plan):
                    region=f'(||->ClassResult<{emitter.rust_type(exited.kind)}>{{{cleanup_body}}})()'
                else:region=f'(async{{{cleanup_body}}}).await'
                setup+=f'let {cleanup}:ClassResult<{emitter.rust_type(exited.kind)}>={region};'
                error=emitter.fresh();previous=emitter.fresh()
                setup+=f'let {exit_value}=match {cleanup}{{Ok(value)=>value,Err(mut {error})=>{{if let Err({previous})={outcome}{{class_with_attach_context(&mut {error},{previous});}}return Err({error});}}}};'
            dispatch=[]
            dispatch.append('Ok(ClassWithFlow::Normal)=>()')
            dispatch.append('Ok(ClassWithFlow::Return(value))=>'+_return_value(emitter,'value'))
            dispatch.append('Ok(ClassWithFlow::Break)=>'+_loop_transfer(emitter,False))
            dispatch.append('Ok(ClassWithFlow::Continue)=>'+_loop_transfer(emitter,True))
            if record.choices:
                dispatch.append(f'Err(error)=>{{if !{suppressed}{{return Err(error);}}}}')
            elif record.can_suppress and record.builtin is not None:
                from .native_contextlib import suppresses
                truth=suppresses(self.model,'error',record.builtin)
                dispatch.append(f'Err(error)=>{{if !({truth}){{return Err(error);}}}}')
            elif record.can_suppress:
                from .native_builtin_singletons import has_singleton
                truth=emitter.truth(Expression(exit_value,exited.kind),item.context_expr,identity=('context_exit_truth',index))
                if has_singleton(exited.kind):
                    checked=emitter.fresh()
                    dispatch.append(f'Err(previous)=>{{let {checked}:ClassResult<bool>=(||->ClassResult<bool>{{Ok({truth})}})();match {checked}{{Ok(true)=>(),Ok(false)=>return Err(previous),Err(mut error)=>{{class_with_attach_context(&mut error,previous);return Err(error);}}}}}}')
                else:dispatch.append(f'Err(error)=>{{if !({truth}){{return Err(error);}}}}')
            else:dispatch.append('Err(error)=>return Err(error)')
            return '{'+setup+'match '+outcome+'{'+','.join(dispatch)+'}}'
        return emit_item(0)


def _return_value(emitter,value):
    if getattr(emitter,'context_flow_boundaries',()):return 'return Ok(ClassWithFlow::Return('+value+'))'
    return 'return Ok('+value+')'


def _loop_transfer(emitter,continuing):
    boundaries=getattr(emitter,'context_flow_boundaries',())
    if boundaries and len(emitter.loops)<=boundaries[-1]:
        return 'return Ok(ClassWithFlow::'+('Continue'if continuing else'Break')+')'
    if emitter.loops:
        from .native_loop_else import transfer
        return transfer(emitter,continuing)
    return 'unreachable!("context control contradicts lexical loop proof")'


def control_statement(emitter,node):
    if not getattr(emitter,'context_flow_boundaries',()):return None
    from .native_classes import Expression,shape
    if isinstance(node,ast.Return):
        value=Expression('()','none')if node.value is None else emitter.expression(node.value)
        return _return_value(emitter,emitter.coerce(value,shape(emitter.plan.result),node))+';'
    if isinstance(node,(ast.Break,ast.Continue))and len(emitter.loops)<=emitter.context_flow_boundaries[-1]:
        return _loop_transfer(emitter,isinstance(node,ast.Continue))+';'
    return None


def runtime(source,model):
    """Select richer error layout only for reached native cleanup regions."""
    if not model.context_managers.used:return source
    from .rust_pruning import _lex
    from .native_exception_runtime import error_record_site
    tokens,_,pairs=_lex(source);edits=[];declarations=0;constructors=0
    for index,token in enumerate(tokens[:-1]):
        if token.text!='NativeErrorData'or tokens[index+1].text!='{':continue
        if not error_record_site(tokens,index):continue
        close=tokens[pairs[index+1]]
        prefix=''if source[:close.start].rstrip().endswith(',')else','
        if index and tokens[index-1].text=='struct':
            field='context:Option<Box<NativeError>>';declarations+=1
        else:field='context:None';constructors+=1
        edits.append((close.start,close.start,prefix+field))
    assert declarations==1 and constructors>0,(declarations,constructors)
    anchor='if let Err(error)=result {'
    start=source.rfind(anchor);assert start>=0
    opening=start+len(anchor)-1
    token_index=next(index for index,token in enumerate(tokens)if token.start==opening)
    close=tokens[pairs[token_index]]
    edits.append((opening+1,close.start,'class_with_render_error(&error);std::process::exit(1);'))
    for begin,end,text in sorted(edits,reverse=True):source=source[:begin]+text+source[end:]
    source+='''
enum ClassWithFlow<T>{Normal,Return(T),Break,Continue}
fn class_with_attach_context(error:&mut NativeError,previous:NativeError){
 let mut current=error.0.as_mut();
 while let Some(ref mut context)=current.context{current=context.0.as_mut();}
 current.context=Some(Box::new(previous));
}
fn class_with_render_error(error:&NativeError){
 if let Some(context)=&error.context{class_with_render_error(context);eprintln!("\\nDuring handling of the above exception, another exception occurred:\\n");}
 eprintln!("Traceback (most recent call last):");
 {let native_frames:Vec<(&str,usize,&str)>=error.frames.iter().rev().map(|&(line,function)|(function.0,line,function.1)).chain(std::iter::once((error.function.0,error.line,error.function.1))).collect();let mut native_last:Option<(&str,usize,&str)>=None;let mut native_count=0_usize;for &native_frame in native_frames.iter(){if native_last!=Some(native_frame){if native_count>3{let native_more=native_count-3;eprintln!("  [Previous line repeated {} more time{}]",native_more,if native_more>1{"s"}else{""});}native_last=Some(native_frame);native_count=0;}native_count+=1;if native_count>3{continue;}eprintln!("  File {:?}, line {}, in {}",native_frame.0,native_frame.1,native_frame.2);}if native_count>3{let native_more=native_count-3;eprintln!("  [Previous line repeated {} more time{}]",native_more,if native_more>1{"s"}else{""});}}
 eprintln!("{}",error.message.as_str());
}
'''
    from .native_context_exceptions import runtime as metadata_runtime
    return source+metadata_runtime(model)
