"""Bound builtin text operations reuse native kernels and captured operands."""
from dataclasses import dataclass
from .call_semantics import FunctionSignature,CallBindingError
from .native_types import alternatives

STRIP_NAMES=frozenset({'strip','lstrip','rstrip'})
STRIP_SIGNATURE=FunctionSignature.declaration(('chars',),positional_only=('chars',),default_names=('chars',))


@dataclass
class TextSite:
    name:str
    error:str|None=None


def _sites(model):
    if not hasattr(model,'text_operation_sites'):model.text_operation_sites={}
    return model.text_operation_sites


def bind(arguments,keywords,default):
    try:return STRIP_SIGNATURE.bind(arguments,keywords,{'chars':default}).by_name,None
    except CallBindingError:
        return None,'keywords'if keywords else'count'


def requires_frames(unit,analysis):
    from .native_text_encoding import requires_frames as encode_requires_frames
    if encode_requires_frames(unit,analysis):return True
    from .native_class_text_format import requires_frames as format_requires_frames
    if format_requires_frames(unit,analysis):return True
    from .native_ascii_text_case import requires_frames as case_requires_frames
    if case_requires_frames(unit,analysis):return True
    from .native_text_transforms import requires_frames as transform_requires_frames
    if transform_requires_frames(unit,analysis):return True
    from .native_text_partition import requires_frames as partition_requires_frames
    if partition_requires_frames(unit,analysis):return True
    from .native_class_text_replace import requires_frames as replace_requires_frames
    if replace_requires_frames(unit,analysis):return True
    from .native_class_text_search import requires_frames as search_requires_frames
    if search_requires_frames(unit,analysis):return True
    import ast
    from .native_constraints import MethodValue,value
    from .native_text_receiver_facts import builtin_text_receiver_kinds
    from .call_semantics import normalize_call
    nodes={unit.ordinal(node):node for node in ast.walk(unit.tree)}
    for scope in analysis.scopes.values():
        for ordinal,fact in scope.calls.items():
            for identity in fact.identity.alternatives:
                if isinstance(identity,MethodValue)and identity.name=='decode':
                    node=nodes.get(ordinal)
                    if (isinstance(node,ast.Call)and isinstance(node.func,ast.Attribute)
                            and identity.site==unit.ordinal(node.func)
                            and builtin_text_receiver_kinds(unit,scope,node,identity,allowed={'bytes'})
                            and _decode_policy(node)==('ascii','strict')):return True
                if not isinstance(identity,MethodValue)or identity.name not in STRIP_NAMES:continue
                kinds=builtin_text_receiver_kinds(unit,scope,nodes.get(ordinal),identity)
                if not kinds:continue
                if kinds!={'str'}:return True
                bound,error=bind(fact.positional,fact.keywords,value('none'))
                if error:return True
                characters=bound['chars']
                if characters.unknown or characters.unbound or not characters.alternatives<={'str','none'}:return True
                if 'none'in characters.alternatives:
                    try:original=STRIP_SIGNATURE.plan(normalize_call(nodes[ordinal])).capture(lambda expression,parameter:expression,defaults={'chars':None})['chars']
                    except CallBindingError:return True
                    if original is not None and not(isinstance(original,ast.Constant)and original.value is None):return True
    return False


def analyze(model,plan,node,receiver,arguments,keywords,environment=None):
    from .native_stdlib_string import analyze_method as stdlib_string_method
    formatted=stdlib_string_method(model,plan,node,receiver,arguments,keywords,environment)
    if formatted is not None:return formatted
    from .native_text_encoding import analyze as analyze_encode
    encoded=analyze_encode(model,plan,node,receiver,arguments,keywords)
    if encoded is not None:return encoded
    from .native_class_text_format import analyze as analyze_format
    formatted=analyze_format(model,plan,node,receiver,arguments,keywords,environment)
    if formatted is not None:return formatted
    from .native_ascii_text_case import analyze as analyze_case
    changed=analyze_case(model,plan,node,receiver,arguments,keywords)
    if changed is not None:return changed
    from .native_text_transforms import analyze as analyze_transform
    transformed=analyze_transform(model,plan,node,receiver,arguments,keywords)
    if transformed is not None:return transformed
    from .native_text_partition import analyze as analyze_partition
    partitioned=analyze_partition(model,plan,node,receiver,arguments,keywords)
    if partitioned is not None:return partitioned
    from .native_class_text_replace import analyze as analyze_replace
    replacement=analyze_replace(model,plan,node,receiver,arguments,keywords)
    if replacement is not None:return replacement
    from .native_class_text_search import analyze as analyze_search
    search=analyze_search(model,plan,node,receiver,arguments,keywords)
    if search is not None:return search
    from .native_classes import Cell,shape
    from .native_bytearray import BYTEARRAY
    name=node.func.attr
    if name=='decode'and all(kind in {'bytes',BYTEARRAY}for kind in alternatives(shape(receiver))):
        policy=_decode_policy(node)
        if policy is None:
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,'this decode call needs a codec or error-handler policy beyond literal UTF-8 (strict, replace, ignore) and literal ASCII (strict)',proof='bytes and bytearray codec and decoding error policy')
        model.__dict__.setdefault('bytes_decode_policies',{})[(plan.index,id(node))]=policy
        return model.cell(plan,node,'str')
    if name not in STRIP_NAMES:return None
    kinds=alternatives(shape(receiver))
    if not kinds or not all(kind in {'str','bytes'}for kind in kinds):return None
    _,error=bind(arguments,keywords,Cell('none'))
    _sites(model)[(plan.index,id(node))]=TextSite(name,error)
    result=model.cell(plan,node)
    for kind in kinds:model.contribute(result,Cell(kind),node)
    return result


def emit(emitter,node,receiver,arguments,keywords,wanted):
    from .native_stdlib_string import emit_method as stdlib_string_method
    formatted=stdlib_string_method(emitter,node,receiver,arguments,keywords,wanted)
    if formatted is not None:return formatted
    from .native_text_encoding import emit as emit_encode
    encoded=emit_encode(emitter,node,receiver,arguments,keywords,wanted)
    if encoded is not None:return encoded
    from .native_class_text_format import emit as emit_format
    formatted=emit_format(emitter,node,receiver,arguments,keywords,wanted)
    if formatted is not None:return formatted
    from .native_ascii_text_case import emit as emit_case
    changed=emit_case(emitter,node,receiver,arguments,keywords,wanted)
    if changed is not None:return changed
    from .native_text_transforms import emit as emit_transform
    transformed=emit_transform(emitter,node,receiver,arguments,keywords,wanted)
    if transformed is not None:return transformed
    from .native_text_partition import emit as emit_partition
    partitioned=emit_partition(emitter,node,receiver,arguments,keywords,wanted)
    if partitioned is not None:return partitioned
    from .native_class_text_replace import emit as emit_replace
    replacement=emit_replace(emitter,node,receiver,arguments,keywords,wanted)
    if replacement is not None:return replacement
    from .native_class_text_search import emit as emit_search
    search=emit_search(emitter,node,receiver,arguments,keywords,wanted)
    if search is not None:return search
    from .native_classes import Expression,ClassUnsupported,domain
    from .native_unions import project,union_kind
    from .native_class_builtins import _error,_type_name
    policy=getattr(emitter.model,'bytes_decode_policies',{}).get((emitter.plan.index,id(node)))
    if policy is not None:
        codec,errors=policy

        def decode(kind,source):
            held=emitter.fresh()
            if kind=='bytes':
                setup='let '+held+':&[u8]=&('+source+');'
            else:
                loan=emitter.fresh()
                setup='let '+loan+'=('+source+').0.borrow();let '+held+':&[u8]=&'+loan+';'
            if codec=='ascii':
                emitter.model.class_ascii_decode_required=True
                result=emitter.at('class_ascii_decode('+held+')',node)
            elif errors=='replace':
                # The replacement covers one maximal invalid UTF-8 subpart.
                result='String::from_utf8_lossy('+held+').into_owned()'
            elif errors=='ignore':
                result=('let mut text=String::new();for chunk in '+held+'.utf8_chunks(){'
                        'text.push_str(chunk.valid());}text')
            else:
                emitter.model.class_utf8_errors_required=True
                result=emitter.at('std::str::from_utf8('+held+').map(str::to_owned).map_err(|error|class_utf8_error_text('+held+',error))',node)
            code='NativeText::from({'+setup+result+'})'
            return emitter.coerce(Expression(code,'str'),wanted,node)

        return Expression(project(receiver.kind,receiver.code,decode),wanted)
    site=_sites(emitter.model).get((emitter.plan.index,id(node)))
    if site is None:return None
    bound,error=bind(arguments,list(keywords.items()),Expression('()','none'))
    def owner_branch(kind,text):
        if error:
            message=(f'TypeError: {kind}.{site.name}() takes no keyword arguments'if error=='keywords'
                     else f'TypeError: {site.name} expected at most 1 argument, got {len(arguments)}')
            return _error(emitter,node,wanted,'"'+message+'".to_owned()').code
        characters=bound['chars']
        def chars_branch(chars_kind,chars):
            from .native_class_text_search import buffer_needle
            raw=buffer_needle(chars_kind,chars)if kind=='bytes'else None
            if raw is not None:
                # bytes.strip takes any buffer of characters to remove.
                held=emitter.fresh()
                return '{let '+held+':Vec<u8>='+raw+';'+chars_branch('bytes',held)+'}'
            if chars_kind not in {kind,'none'}:
                if kind=='bytes'and domain(chars_kind)=='object':
                    raise ClassUnsupported(node,'these bytes stripping characters need a user buffer protocol; the native strip adapter currently accepts builtin bytes or None',types=(('chars',chars_kind),),proof='strip builtin byte buffer representation')
                message=('"TypeError: '+site.name+' arg must be None or str".to_owned()'if kind=='str'else
                         'format!("TypeError: a bytes-like object is required, not \'{}\'",'+_type_name(emitter,Expression(chars,chars_kind),node)+')')
                return _error(emitter,node,wanted,message).code
            optional='None'if chars_kind=='none'else'Some(('+chars+').as_str())'if kind=='str'else'Some(('+chars+').as_slice())'
            name='native_text_strip'if kind=='str'else'native_frame_bytes_strip'
            code=name+'(&('+text+'),'+optional+','+str(site.name!='rstrip').lower()+','+str(site.name!='lstrip').lower()+')'
            if kind=='str':code='NativeText::from('+code+')'
            return emitter.coerce(Expression(code,kind),wanted,node)
        return project(characters.kind,characters.code,chars_branch)if union_kind(characters.kind)else chars_branch(characters.kind,characters.code)
    code=project(receiver.kind,receiver.code,owner_branch)if union_kind(receiver.kind)else owner_branch(receiver.kind,receiver.code)
    return Expression(code,wanted)


BYTES_STRIP=r'''
fn native_frame_bytes_strip(text:&[u8],characters:Option<&[u8]>,left:bool,right:bool)->Vec<u8>{
    let matches=|byte:u8|characters.map_or_else(||matches!(byte,9..=13|32),|characters|characters.contains(&byte));
    let mut start=0;let mut stop=text.len();
    if left{while start<stop&&matches(text[start]){start+=1;}}
    if right{while stop>start&&matches(text[stop-1]){stop-=1;}}
    text[start..stop].to_vec()
}
'''


def runtime(model):
    from .native_class_text_replace import runtime as replace_runtime
    replacement=replace_runtime(model)
    from .native_class_text_search import runtime as search_runtime
    search=search_runtime(model)
    if getattr(model,'class_utf8_errors_required',False):search+='\n'+UTF8_ERRORS
    if getattr(model,'class_ascii_decode_required',False):search+='\n'+ASCII_DECODE
    if not getattr(model,'text_operation_sites',None):return replacement+'\n'+search
    from .native_text_methods import HELPERS
    return HELPERS+'\n'+BYTES_STRIP+'\n'+replacement+'\n'+search


UTF8_ERRORS=r'''
fn class_utf8_error_text(data:&[u8],error:std::str::Utf8Error)->String{
    // PyUnicode_DecodeUTF8 error ranges and reasons for the strict handler.
    let start=error.valid_up_to();
    let (end,reason)=match error.error_len(){
        None=>(data.len(),"unexpected end of data"),
        Some(length)=>{let first=data[start];if first<0xC2||first>0xF4{(start+1,"invalid start byte")}else{(start+length,"invalid continuation byte")}}
    };
    if end-start==1{format!("UnicodeDecodeError: 'utf-8' codec can't decode byte 0x{:02x} in position {}: {}",data[start],start,reason)}
    else{format!("UnicodeDecodeError: 'utf-8' codec can't decode bytes in position {}-{}: {}",start,end-1,reason)}
}
'''


ASCII_DECODE=r'''
fn class_ascii_decode(data:&[u8])->Result<String,String>{
    if let Some(index)=data.iter().position(|byte|!byte.is_ascii()){
        return Err(format!("UnicodeDecodeError: 'ascii' codec can't decode byte 0x{:02x} in position {}: ordinal not in range(128)",data[index],index));
    }
    Ok(std::str::from_utf8(data).expect("validated ASCII").to_owned())
}
'''


def _decode_policy(node):
    """A proved builtin codec and error-handler pair for a literal call."""
    import ast
    from .native_text_encoding import ascii_name,utf8_name
    if any(isinstance(argument,ast.Starred)for argument in node.args)or any(keyword.arg is None for keyword in node.keywords):return None
    if len(node.args)>2:return None
    bound=dict(zip(('encoding','errors'),node.args))
    for keyword in node.keywords:
        if keyword.arg not in {'encoding','errors'}or keyword.arg in bound:return None
        bound[keyword.arg]=keyword.value
    def literal(value):return value.value if isinstance(value,ast.Constant)and type(value.value)is str else None
    codec='utf8'
    if 'encoding'in bound:
        encoding=literal(bound['encoding'])
        if encoding is None or '\0'in encoding:return None
        if ascii_name(encoding):codec='ascii'
        elif not utf8_name(encoding):return None
    errors=literal(bound['errors'])if 'errors'in bound else'strict'
    supported={'strict'}if codec=='ascii'else{'strict','replace','ignore'}
    return (codec,errors)if errors in supported else None
