"""Direct operations on statically compiled statement-yield generator frames."""
from .native_types import EMPTY,alternatives


METHODS={'send':1,'throw':1,'close':0}


def analyze(model,plan,node,receiver,environment):
    from .native_classes import ClassUnsupported,shape
    from .native_exception_values import ExceptionValue,exception_subclass

    operation=node.func.attr
    if operation not in METHODS:return None
    kind=shape(receiver)
    candidates=alternatives(kind)
    generators=[part for part in candidates if getattr(getattr(part,'record',None),'operation',None)=='source_generator']
    if not generators:return None
    if len(candidates)!=1:
        raise ClassUnsupported(node,'this source generator method needs one retained frame layout',
                               proof='typed source generator receiver')
    if len(node.args)!=METHODS[operation] or node.keywords:
        raise ClassUnsupported(node,'source generator '+operation+' needs its supported positional signature',
                               proof='native generator method call binding')
    values=[model.expression(plan,arg,environment) for arg in node.args]
    record=kind.record
    if operation=='send':
        if shape(values[0]) is None and not model.final:return model.cell(plan,node)
        if shape(values[0])!='none':
            raise ClassUnsupported(node,'source generator send() currently needs a None value; non-None '
                                   'values require generator start checks and a retained send-value channel',
                                   proof='source statement-yield resumption without a value')
        result=model.iterators.demand(plan,node,receiver,environment)
    elif operation=='close':
        model.activate_frame(plan,node,record.generator_plan,environment)
        if record.generator_plan.source_generator.has_finally:record.native_throw=True
        result=model.cell(plan,node,'none')
    else:
        thrown=shape(values[0])
        if thrown is None and not model.final:return model.cell(plan,node)
        if not isinstance(thrown,ExceptionValue) or exception_subclass(thrown.record.owner,'StopIteration'):
            raise ClassUnsupported(node,'source generator throw() needs a typed exception instance other '
                                   'than StopIteration; exception classes and PEP 479 translation need separate paths',
                                   proof='typed injected source generator exception')
        record.native_throw=True
        model.activate_frame(plan,node,record.generator_plan,environment)
        result=model.cell(plan,node,EMPTY)
    model.exceptions.require(node)
    model.__dict__.setdefault('native_source_generator_methods',{})[plan.index,id(node)]=record
    return model.remember(plan,node,result)


def _location(emitter,plan):
    from .native import _string
    if hasattr(emitter.model,'module_linker'):
        from .native_source_filenames import reference
        return f'({reference(emitter.model,plan.source_unit.filename)},{_string(plan.scope)})'
    return _string(plan.scope)


def emit(emitter,node):
    from .native_classes import Expression

    record=getattr(emitter.model,'native_source_generator_methods',{}).get((emitter.plan.index,id(node)))
    if record is None:return None
    operation=node.func.attr
    wanted=emitter.kind(node)
    before,owner=emitter.capture(emitter.expression(node.func.value))
    values=[]
    for argument in node.args:
        setup,value=emitter.capture(emitter.expression(argument))
        before+=setup
        values.append(value)
    if operation=='send':
        from .native_exception_values import stop_iteration
        before+='let _='+values[0].code+';'
        step=emitter.model.iterators.pull(emitter,node,owner,stop='propagate')
        item=emitter.coerce(Expression('yielded',step.kind),wanted,node)
        absent=stop_iteration(emitter,node,wanted)
        return Expression('{'+before+f'match {step.code}{{Some(yielded)=>{item},None=>{absent}}}'+'}',wanted)
    state,frame=emitter.fresh(),emitter.fresh()
    running=emitter.at('Err::<(),String>("ValueError: generator already executing".to_owned())',node)
    cleanup=record.generator_plan.source_generator.has_finally
    before+=(f'let {"mut " if cleanup else ""}{frame}={{let mut {state}={owner.code}.borrow_mut();'
             f'if {state}.running{{{running};}}'
             +(f'{state}.running=true;' if cleanup else '')+f'{state}.frame.take()}};')
    if operation=='close' and not cleanup:return Expression('{'+before+'drop('+frame+');()}',wanted)
    line,raised=emitter.fresh(),emitter.fresh()
    location=_location(emitter,record.generator_plan)
    caller=emitter.location_code()
    before+=f'let {line}={frame}.as_ref().map(|frame|frame.throw_line);'
    if cleanup:
        finished=emitter.fresh()
        cleanup_call=f'class_source_generator_cleanup_{record.generator_plan.index}(frame)'
        cleanup_code=(f'let {finished}=match {frame}.as_mut(){{Some(frame)=>{cleanup_call},None=>Ok(())}};'
                      f'{owner.code}.borrow_mut().running=false;drop({frame});')
        push=f'error.class_exception_push_frame(({node.lineno},{caller}));'
        if operation=='close':
            error=(f'if let Err(mut error)={finished}{{'
                   f'let previous=native_error("GeneratorExit".to_owned(),{line}.unwrap_or({node.lineno}),{location});'
                   f'class_exception_attach_context(&mut error,previous);{push}return Err(error);}}')
            return Expression('{'+before+cleanup_code+error+'()}',wanted)
    thrown=values[0]
    payload=f'{thrown.code}.payload.clone(),{thrown.code}.trace.clone()'
    from .native_exception_groups import is_group
    group=is_group(thrown.kind.record.owner)
    binding='mut ' if group or cleanup else ''
    push=f'error.class_exception_push_frame(({node.lineno},{caller}));' if not cleanup else ''
    before+=(f'let {binding}{raised}=match {line}{{Some(line)=>{{'
             f'let {"mut " if push else ""}error=class_exception_raise({payload},line,{location});'
             f'{push}error}},'
             f'None=>class_exception_raise({payload},{node.lineno},{caller})}};')
    if group:
        before+=f'{raised}.group=Some({thrown.code}.group.clone());class_exception_sync(&{raised});'
    if cleanup:
        before+=cleanup_code
        before+=(f'if let Err(mut error)={finished}{{class_exception_attach_context(&mut error,{raised});'
                 f'error.class_exception_push_frame(({node.lineno},{caller}));return Err(error);}}'
                 f'if {line}.is_some(){{{raised}.class_exception_push_frame(({node.lineno},{caller}));}}')
    return Expression('{'+before+f'return Err({raised});'+'}',wanted)
