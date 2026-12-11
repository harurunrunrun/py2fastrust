"""Owned eager word snapshots with lazy canonical integer conversion."""
import ast
from dataclasses import dataclass

from .references import BuiltinIdentity


@dataclass(frozen=True)
class IntegerWordMap:
    source:object
    source_kind:str

    def owned(self,record):return (self.source_kind,)

    def demand(self,registry,plan,node,record,environment,active):return record.element

    def may_call(self,registry,record,seen):return False

    def fields(self,emitter,record):
        return f'source:{emitter.rust_type(self.source_kind)},words:Vec<(usize,usize)>,index:usize'

    def pull(self,registry,emitter,node,value,active):
        from .native_classes import Expression,shape
        state,first,length,word=(emitter.fresh()for _ in range(4))
        view=f'{state}.source.as_str()'if self.source_kind=='str'else f'{state}.source.as_slice()'
        parse='class_parse_text'if self.source_kind=='str'else'class_parse_bytes'
        parsed=emitter.at(f'{parse}({word})',node)
        code=('{'+f'let mut {state}=({value.code}).borrow_mut();'
              f'if let Some(({first},{length}))={state}.words.get({state}.index).copied(){{'
              f'{state}.index+=1;let {word}=&({view})[{first}..{first}+{length}];Some({parsed})'
              '}else{None}}')
        return Expression(code,shape(value.kind.record.element))


def prepare(model):
    """Select storage only after the shared value/call solution is complete."""
    from .native_classes import shape
    from .native_class_iterators import iterator_kind
    for record in model.iterators.records:
        if record.operation!='map'or len(record.input_types)!=1:continue
        node=record.node;plan=record.plan
        if not isinstance(node,ast.Call)or len(node.args)!=2 or any(isinstance(a,ast.Starred)for a in node.args):continue
        if any(keyword.arg!='strict'for keyword in node.keywords):continue
        result=model.records.get((plan.index,id(node)))
        if result is None or shape(result)!=record.kind:continue
        callback=shape(record.callback)
        if not getattr(callback,'_native_function_reference',False)or callback.targets!=(BuiltinIdentity('int'),):continue
        site=model.callable_cells.sites.get((plan.index,id(node)))
        if site is not None:
            if site.targets or site.members or set(site.builtins)!={BuiltinIdentity('map')}:continue
        elif not(isinstance(node.func,ast.Name)and node.func.id=='map'
                 and model.resolved_name(plan,node.func)not in plan.declared
                 and 'map'not in model.global_written_names):continue
        source=node.args[1]
        if not isinstance(source,ast.Call)or not isinstance(source.func,ast.Attribute):continue
        if (plan.index,id(source))not in getattr(model,'text_split_sites',{}):continue
        receiver=model.records.get((plan.index,id(source.func.value)))
        if receiver is None or shape(receiver)not in {'str','bytes'}:continue
        record.adapter=IntegerWordMap(source,shape(receiver))


def emit_call(emitter,node):
    from .native_classes import Expression
    from .native_class_iterators import iterator_kind
    from .call_semantics import normalize_call
    kind=emitter.kind(node)
    direct=emit_immediate_list(emitter,node,kind)
    if direct is not None:return direct
    if not iterator_kind(kind):return None
    record=kind.record;adapter=getattr(record,'adapter',None)
    if not isinstance(adapter,IntegerWordMap)or record.node is not node:return None
    record.emitted=True
    setup=''
    # Even a statically proved identity keeps its actual binding read and error.
    for expression in (node.func,node.args[0]):
        # An unshadowed direct builtin has no stored callable expression. Its
        # namespace identity was proved by prepare; saved aliases keep reads.
        if (emitter.plan.index,id(expression))not in emitter.model.records:continue
        setup+='let _='+emitter.expression(expression).code+';'
    source=adapter.source
    before,receiver=emitter.capture(emitter.expression(source.func.value));setup+=before
    positional=[];keywords={}
    for argument in normalize_call(source).evaluation_order:
        before,value=emitter.capture(emitter.expression(argument.expression));setup+=before
        if argument.name is None:positional.append(value)
        else:keywords[argument.name]=value
    def collect(source_kind,text,cursor,reverse):
        words,part,base=(emitter.fresh()for _ in range(3))
        view=f'({text}).as_str()'if source_kind=='str'else f'({text}).as_slice()'
        reserve=emitter.at(f'{words}.try_reserve(1).map_err(|_|"MemoryError: cannot allocate split words".to_owned())',source)
        return ('{'+f'let {base}=({view}).as_ptr()as usize;let mut {words}=Vec::<(usize,usize)>::new();'
                f'for {part} in {cursor}{{{reserve};{words}.push(({part}.as_ptr()as usize-{base},{part}.len()));}}'
                +(f'{words}.reverse();'if reverse else'')+
                f'Rc::new(RefCell::new(ClassIteratorState_{record.index}{{source:{text},words:{words},index:0}}))'+'}')
    from .native_class_splits import emit
    snapshot=emit(emitter,source,receiver,positional,keywords,kind,collector=collect)
    before,snapshot=emitter.capture(snapshot);setup+=before
    for keyword in node.keywords:
        before,value=emitter.capture(emitter.expression(keyword.value));setup+=before
        setup+='let _='+emitter.truth(value)+';'
    return Expression('{'+setup+snapshot.code+'}',kind)


def parse_immediate(emitter,node,count=None,*,consumer=None,shared=False):
    """Fuse a proved immediate map_int source without allocating text words."""
    from .native_classes import domain
    if not isinstance(node,ast.Call)or len(node.args)!=2:return None
    kind=emitter.kind(node)
    if domain(kind)!='map_int':
        from .native_class_iterators import iterator_kind
        if not iterator_kind(kind):return None
        record=kind.record
        if not isinstance(getattr(record,'adapter',None),IntegerWordMap)or record.node is not node:return None
    if any(keyword.arg!='strict'for keyword in node.keywords):return None
    return parse_split(emitter,node.args[1],consumer or node,count,shared,(node.func,node.args[0]),node.keywords)


def parse_split(emitter,source,consumer,count,shared,bindings,options):
    from .call_semantics import normalize_call
    from .native_types import ListType
    if not isinstance(source,ast.Call)or not isinstance(source.func,ast.Attribute):return None
    if (emitter.plan.index,id(source))not in getattr(emitter.model,'text_split_sites',{}):return None
    receiver_kind=emitter.kind(source.func.value)
    if receiver_kind not in {'str','bytes'}:return None
    setup=''
    for expression in bindings:
        if (emitter.plan.index,id(expression))in emitter.model.records:
            setup+='let _='+emitter.expression(expression).code+';'
    previous=getattr(emitter,'text_view_receiver',None),getattr(emitter,'text_view_static',False)
    emitter.text_view_receiver=source.func.value
    # Without split arguments no other input read can run while the words are viewed.
    emitter.text_view_static=not source.args and not source.keywords
    try:before,receiver=emitter.capture(emitter.expression(source.func.value))
    finally:emitter.text_view_receiver,emitter.text_view_static=previous
    setup+=before
    positional=[];keywords={}
    for argument in normalize_call(source).evaluation_order:
        before,value=emitter.capture(emitter.expression(argument.expression));setup+=before
        if argument.name is None:positional.append(value)
        else:keywords[argument.name]=value
    wanted=ListType('int')
    stack=count is not None and count<=32 and not shared
    def map_options():
        code=''
        for keyword in options:
            before,value=emitter.capture(emitter.expression(keyword.value));code+=before
            code+='let _='+emitter.truth(value)+';'
        return code
    def collect(kind,text,cursor,reverse):
        words,part,base,values,first,length,word=(emitter.fresh()for _ in range(7))
        view=f'({text}).as_str()'if kind=='str'else f'({text}).as_slice()'
        parse='class_parse_text'if kind=='str'else'class_parse_bytes'
        if count is None and not reverse:
            cursor_name=emitter.fresh()
            parsed=emitter.at(f'{parse}({part})',consumer)
            reserve=emitter.at(f'{values}.try_reserve(1).map_err(|_|"MemoryError: cannot allocate integers".to_owned())',consumer)
            body=f'let {cursor_name}={cursor};'+map_options()+f'let mut {values}=Vec::<NativeInt>::new();'
            body+=f'for {part} in {cursor_name}{{let {word}={parsed};{reserve};{values}.push({word});}}'
            return '{'+body+(f'class_list({values})'if shared else values)+'}'
        if stack:
            size=count+1
            total,start=emitter.fresh(),emitter.fresh()
            body=(f'let {base}=({view}).as_ptr()as usize;'
                f'let mut {words}:[Option<(usize,usize)>;{size}]=std::array::from_fn(|_|None);'
                f'let mut {total}=0_usize;')
            if reverse:body+=f'let mut {start}=0_usize;'
            body+=(f'for {part} in {cursor}{{if {total}<{size}{{'
                f'{words}[{total}]=Some(({part}.as_ptr()as usize-{base},{part}.len()));{total}+=1;}}')
            if reverse:
                body+=(f'else{{{words}[{start}]=Some(({part}.as_ptr()as usize-{base},{part}.len()));'
                    f'{start}=({start}+1)%{size};}}')
            body+='}'+map_options()
            body+=f'let mut {values}:[Option<NativeInt>;{count}]=std::array::from_fn(|_|None);'
            index=emitter.fresh()
            position=(f'if {index}<{total}{{{words}[({start}+{total}-1-{index})%{size}]}}else{{None}}'
                if reverse else f'{words}[{index}]')
            position=emitter.at('('+position+f').ok_or_else(||format!("ValueError: not enough values to unpack (expected {count}, got {{}})",{index}))',consumer)
            parsed=emitter.at(f'{parse}({word})',consumer)
            body+=(f'for {index} in 0..{count}{{let ({first},{length})={position};'
                f'let {word}=&({view})[{first}..{first}+{length}];{values}[{index}]=Some({parsed});}}')
            extra_position=(f'{words}[({start}+{total}-1-{count})%{size}]'if reverse else f'{words}[{count}]')
            extra=emitter.at(f'Err::<(),String>("ValueError: too many values to unpack (expected {count})".to_owned())',consumer)
            body+=(f'if {total}>{count}{{let ({first},{length})=({extra_position}).unwrap();'
                f'let {word}=&({view})[{first}..{first}+{length}];let _={parsed};{extra};}}')
            return '{'+body+f'{values}.map(Option::unwrap)'+'}'
        reserve=emitter.at(f'{words}.try_reserve(1).map_err(|_|"MemoryError: cannot allocate split words".to_owned())',source)
        body=(f'let {base}=({view}).as_ptr()as usize;let mut {words}=Vec::<(usize,usize)>::new();'
              f'for {part} in {cursor}{{{reserve};{words}.push(({part}.as_ptr()as usize-{base},{part}.len()));}}')
        if reverse:body+=f'{words}.reverse();'
        body+=map_options()
        limit=f'{words}.len()'if count is None else str(count)
        body+=f'let mut {values}=Vec::<NativeInt>::new();'
        body+=emitter.at(f'{values}.try_reserve_exact({limit}).map_err(|_|"MemoryError: cannot allocate integers".to_owned())',consumer)+';'
        parsed=emitter.at(f'{parse}({word})',consumer)
        if count is None:
            body+=f'for ({first},{length})in {words}{{let {word}=&({view})[{first}..{first}+{length}];{values}.push({parsed});}}'
        else:
            index=emitter.fresh()
            position=emitter.at(f'{words}.get({index}).copied().ok_or_else(||format!("ValueError: not enough values to unpack (expected {count}, got {{}})",{index}))',consumer)
            body+=f'for {index} in 0..{count}{{let ({first},{length})={position};let {word}=&({view})[{first}..{first}+{length}];{values}.push({parsed});}}'
            extra=emitter.at(f'Err::<(),String>("ValueError: too many values to unpack (expected {count})".to_owned())',consumer)
            body+=f'if let Some(({first},{length}))={words}.get({count}).copied(){{let {word}=&({view})[{first}..{first}+{length}];let _={parsed};{extra};}}'
        return '{'+body+(f'class_list({values})'if shared else values)+'}'
    from .native_class_splits import emit
    result=emit(emitter,source,receiver,positional,keywords,wanted,collector=collect,
        result_rust_type=f'[NativeInt;{count}]'if stack else None if shared else 'Vec<NativeInt>')
    code='{'+setup+result.code+'}'
    return code


def emit_comprehension(emitter,node,wanted):
    """Use the same borrowed word stream for a canonical integer comprehension."""
    from .native_classes import Expression
    from .native_physical_list_builtins import static_builtin
    from .native_types import ListType
    if wanted!=ListType('int') or len(node.generators)!=1:return None
    generator,=node.generators
    call=node.elt
    if (generator.is_async or generator.ifs or not isinstance(generator.target,ast.Name)
            or not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name)
            or call.func.id!='int' or len(call.args)!=1 or call.keywords
            or not isinstance(call.args[0],ast.Name) or call.args[0].id!=generator.target.id
            or (emitter.plan.index,id(call.func))in emitter.model.records
            or not static_builtin(emitter.model,emitter.plan,call.func,'int')):
        return None
    model=emitter.model
    if model.resolved_name(emitter.plan,call.args[0])!=model.resolved_name(emitter.plan,generator.target):
        return None
    result=parse_split(emitter,generator.iter,call,None,True,(),())
    return None if result is None else Expression(result,wanted)


def emit_unpack_assignment(emitter,node):
    """Consume a fresh canonical integer-word map without materializing it."""
    from .native_class_iterators import iterator_kind
    if not isinstance(node,ast.Assign)or len(node.targets)!=1:return None
    target=node.targets[0]
    if not isinstance(target,(ast.Tuple,ast.List)):return None
    kind=emitter.kind(node.value)
    if not iterator_kind(kind):return None
    if kind.record.node is not node.value or not isinstance(getattr(kind.record,'adapter',None),IntegerWordMap):return None
    record=getattr(emitter.model,'unpack_sites',{}).get((emitter.plan.index,id(target)))
    from .native_class_unpacking import Unpack,emit_star_values
    if not isinstance(record,Unpack)or record.fields is not None:return None
    count=None if record.star is not None else len(target.elts)
    parsed=parse_immediate(emitter,node.value,count,consumer=target)
    if parsed is None:return None
    values=emitter.fresh()
    setup=f'let '+('mut 'if record.star is not None else'')+f'{values}={parsed};'
    if record.star is not None:
        return setup+emit_star_values(emitter,target,record,values,'int')
    from .native_classes import Expression
    return setup+''.join(emitter.assign(child,Expression(f'{values}[{index}].clone()','int'))
                         for index,child in enumerate(target.elts))


def emit_immediate_list(emitter,node,wanted):
    from .native_classes import Expression
    from .native_types import ListType
    if wanted!=ListType('int')or len(node.args)!=1 or node.keywords:return None
    site=emitter.model.callable_cells.sites.get((emitter.plan.index,id(node)))
    if site is not None:
        if site.targets or site.members or set(site.builtins)!={BuiltinIdentity('list')}:return None
    elif not(isinstance(node.func,ast.Name)and node.func.id=='list'
             and emitter.model.resolved_name(emitter.plan,node.func)not in emitter.plan.declared
             and 'list'not in emitter.model.global_written_names):return None
    if isinstance(node.args[0],ast.Starred):return None
    fused=parse_immediate(emitter,node.args[0],consumer=node,shared=True)
    if fused is None:return None
    setup=''
    if (emitter.plan.index,id(node.func))in emitter.model.records:setup+='let _='+emitter.expression(node.func).code+';'
    return Expression('{'+setup+fused+'}',wanted)


def runtime(model):
    if not getattr(model,'input_line_view',False):return ''
    return r'''
#[allow(dead_code)]
struct ClassLineBuffer(std::cell::UnsafeCell<String>);
// SAFETY: generated programs are single-threaded.
unsafe impl Sync for ClassLineBuffer{}
#[allow(dead_code)]
static CLASS_LINE_BUFFER:ClassLineBuffer=ClassLineBuffer(std::cell::UnsafeCell::new(String::new()));
/// input() for a line that is only split and parsed before the next read.
/// SAFETY: the returned view is used only until the words are parsed; no
/// input is read again in between, so the buffer is not modified meanwhile.
#[allow(dead_code)]
fn class_read_line_view(scope:&ClassScope)->Result<&'static String,String> {
    let mut io=scope.io.borrow_mut();
    if !io.output.is_empty(){native_flush_output(&mut io.output)?;}
    let value=unsafe{&mut *CLASS_LINE_BUFFER.0.get()};
    io.input.read_text_into(value,None,true).map_err(StandardInputError::native_message)?;
    if value.is_empty(){return Err("EOFError: EOF when reading a line".into());}
    if value.ends_with('\n'){value.pop();}
    Ok(unsafe{&*(value as *const String)})
}
'''
