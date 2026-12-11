"""Original-AST format fields and canonical format calls over typed values."""
import ast
from functools import lru_cache
from importlib.resources import files
import re
from .references import BuiltinIdentity
from .native_types import alternatives


_BUILTIN_FORMAT_RECEIVERS = frozenset({'int', 'bool', 'int_bool', 'wide', 'float', 'str'})


def _builtin_method(kind):
    return all(part in _BUILTIN_FORMAT_RECEIVERS for part in alternatives(kind))


def analyze_method(model, plan, node, receiver):
    from .native_classes import shape
    if node.func.attr == '__format__' and _builtin_method(shape(receiver)):
        return model.cell(plan, node, 'str')
    return None


def emit_method(emitter, node, receiver, positional, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_classes import Expression
    from .native_unions import project

    if node.func.attr != '__format__' or not _builtin_method(receiver.kind):
        return None
    if keywords or len(positional) != 1:
        arity = 'takes no keyword arguments' if keywords else f'takes exactly one argument ({len(positional)} given)'

        def bad_arity(kind, _code):
            owner = kind if kind in {'float', 'str'} else 'int'
            message = _string(f'TypeError: {owner}.__format__() {arity}')
            return _error(emitter, node, wanted, message + '.to_owned()').code

        return Expression(project(receiver.kind, receiver.code, bad_arity), wanted)
    spec = positional[0]

    def render(kind, code):
        current = Expression('(' + code + ').clone()', kind, spec.constant)
        if kind == 'str':
            return emitter.coerce(format_value(emitter, node, receiver, current), wanted, node)
        name = '"None"' if kind == 'none' else _type_name(emitter, current, node)
        return _error(emitter, node, wanted, f'format!("TypeError: __format__() argument must be str, not {{}}",{name})').code

    return Expression(project(spec.kind, spec.code, render), wanted)


def requires_frames(unit,analysis):
    recorded={site for facts in analysis.scopes.values()for site in facts.expressions}
    return any(isinstance(node,ast.JoinedStr)and unit.ordinal(node)in recorded for node in ast.walk(unit.tree)) or requires_canonical_calls(analysis)


def requires_canonical_calls(analysis):
    """format/repr/ascii calls, and format fields beyond plain str display."""
    return any(any(BuiltinIdentity(name)in fact.identity.alternatives for name in ('format','repr','ascii'))
               for facts in analysis.scopes.values()for fact in facts.calls.values())


def analyze_format(model,plan,node,value,environment,*,specification=None,nonempty=False,identity=None):
    from .native_classes import Environment,shape
    from .native_source_display import analyze as analyze_display
    from .native_source_lengths import analyze_slot
    kind=shape(value)
    spec_kind=shape(specification) if specification is not None else 'str'
    if kind is None or spec_kind is not None and 'str' not in alternatives(spec_kind):
        return
    spec=model.cell_for_kind('str')
    branches=alternatives(kind)
    spec_can_fail=spec_kind is None or any(part!='str' for part in alternatives(spec_kind))
    fork=len(branches)>1 or spec_can_fail
    joined=None
    for branch in branches:
        inside=Environment(environment) if fork else environment
        receiver=value if len(branches)==1 else model.cell_for_kind(branch)
        site=analyze_slot(model,plan,node,receiver,inside,'__format__',identity,arguments=(spec,))
        if site is not None:
            model.exceptions.require(node)
        elif not nonempty:
            analyze_display(model,plan,node,receiver,inside)
        if fork:
            joined=model.join(joined,inside,node,'format_receiver_alternatives')
    if joined is not None:
        if spec_can_fail:
            joined=model.join(joined,environment,node,'format_invalid_specification')
        model.replace_environment(environment,joined)


def analyze_joined(model,plan,node,environment):
    for child in node.values:
        if isinstance(child,ast.FormattedValue):
            value=model.expression(plan,child.value,environment)
            from .native_source_display import analyze as analyze_display
            if child.conversion!=-1:analyze_display(model,plan,child,value,environment,child.conversion in (114,97))
            spec=model.expression(plan,child.format_spec,environment) if child.format_spec is not None else None
            nonempty=(child.format_spec is not None and all(isinstance(part,ast.Constant)and isinstance(part.value,str)for part in child.format_spec.values)
                      and bool(''.join(part.value for part in child.format_spec.values)))
            if child.conversion==-1:analyze_format(model,plan,child,value,environment,specification=spec,nonempty=nonempty)
        else:model.expression(plan,child,environment)
    return model.cell(plan,node,'str')


def conversion(emitter,node,value,mode):
    from .native_classes import Expression
    _display_protocol(emitter,node,value.kind,mode in (114,97),set())
    rendered=emitter.show(value,node,mode in (114,97))
    if mode==97:
        emitter.model.format_ascii_required=True
        rendered=f'native_format_ascii(&({rendered}))'
    return Expression(f'NativeText::from({rendered})','str')


def _display_protocol(emitter,node,kind,representation,seen):
    from .native_classes import ClassUnsupported,domain,shape
    from .native_types import ListType,TupleType,TupleSequenceType,alternatives
    if kind in seen:return
    seen.add(kind)
    for child in alternatives(kind):
        if child!=kind:
            _display_protocol(emitter,node,child,representation,seen);continue
        tag=domain(child)
        if tag=='object':
            methods=emitter.model.classes[child.name].methods
            names=('__repr__',)if representation else('__str__','__repr__')
            # Source observers are analyzed at their original call/format site.
            # Emitter.show consumes that exact canonical callback proof.
        elif isinstance(child,(ListType,TupleSequenceType)):
            _display_protocol(emitter,node,child.element,True,seen)
        elif isinstance(child,TupleType):
            for value in child.fields:_display_protocol(emitter,node,value,True,seen)
        elif getattr(child,'_native_class_mapping',False):
            _display_protocol(emitter,node,shape(child.record.key),True,seen)
            _display_protocol(emitter,node,shape(child.record.value),True,seen)


def emit_joined(emitter,node):
    from .native_classes import Expression
    result=emitter.fresh();parts=[f'let mut {result}=String::new();']
    for child in node.values:
        if isinstance(child,ast.Constant):
            value=emitter.expression(child)
        elif isinstance(child,ast.FormattedValue):
            before,value=emitter.capture(emitter.expression(child.value));parts.append(before)
            if child.conversion!=-1:
                before,value=emitter.capture(conversion(emitter,child,value,child.conversion));parts.append(before)
            if child.format_spec is None:
                value=(format_value(emitter,child,value,Expression('NativeText::new()','str',''))
                       if child.conversion==-1 else value)
            else:
                before,specification=emitter.capture(emitter.expression(child.format_spec));parts.append(before)
                value=format_value(emitter,child,value,specification)
        else:raise AssertionError('unexpected official JoinedStr child')
        parts.append(f'{result}.push_str(&({value.code}));')
    constant=''.join(child.value for child in node.values)if all(isinstance(child,ast.Constant)and isinstance(child.value,str)for child in node.values)else None
    return Expression('{'+''.join(parts)+f'NativeText::from({result})'+'}','str',constant)


def format_value(emitter,node,value,specification,*,identity=None):
    from .native_classes import Expression,ClassUnsupported,domain
    from .native_class_builtins import _type_name,_error
    from .native_unions import project,union_kind
    if union_kind(specification.kind):
        return Expression(project(specification.kind,specification.code,lambda kind,code:
            format_value(emitter,node,value,Expression(f'({code}).clone()',kind),identity=identity).code),'str')
    if specification.kind!='str':
        name='"None"'if specification.kind=='none'else _type_name(emitter,specification,node)
        return _error(emitter,node,'str',f'format!("TypeError: format() argument 2 must be str, not {{}}",{name})')
    if union_kind(value.kind):
        return Expression(project(value.kind,value.code,lambda kind,code:
            format_value(emitter,node,Expression(f'({code}).clone()',kind),specification,identity=identity).code),'str')
    tag=domain(value.kind);spec=specification.code
    if tag=='object':
        from .native_source_lengths import emit_slot,member,sites
        selected=member(emitter.model,value.kind,('__format__',),node)
        if selected is not None:
            site=sites(emitter.model).get((emitter.plan.index,id(node),value.kind,'__format__',identity))
            if site is None:
                raise ClassUnsupported(node,'source __format__ needs an analyzed format callback boundary',
                                       proof='source format argument and callback effects')
            setup,result=emit_slot(emitter,node,value,site,arguments=(specification,))
            def checked(kind,code):
                from .native_types import EmptyType
                if kind=='str':return f'({code}).clone()' if union_kind(result.kind) else code
                if isinstance(kind,EmptyType):return f'native_empty::<NativeText>({code})'
                name=_type_name(emitter,Expression(code,kind),node)
                return _error(emitter,node,'str',f'format!("TypeError: __format__ must return a str, not {{}}",{name})').code
            return Expression('{'+setup+project(result.kind,result.code,checked)+'}','str')
    if specification.constant=='':
        return conversion(emitter,node,value,115)
    if tag=='complex'and specification.constant!='':
        raise ClassUnsupported(node,'complex formatting with a nonempty or dynamic specification requires its numeric format protocol; this native complex carrier currently supports str/repr and empty format specifications',types=(('value',value.kind),),proof='complex numeric format specification')
    if tag == 'int' and emitter.model.integer in {'i64', 'i128'} and isinstance(specification.constant, str):
        radix = re.fullmatch(r'(?:0([1-9][0-9]?))?([boxX])', specification.constant)
        if radix is not None:
            width = int(radix[1] or 1)
            presentation = radix[2]
            rendered = (
                f'{{let padded_integer={emitter.number(value)};let _=&({spec});'
                'let magnitude=padded_integer.unsigned_abs();'
                f'NativeText::from(if padded_integer<0{{format!("-{{:0{width - 1}{presentation}}}",magnitude)}}'
                f'else{{format!("{{:0{width}{presentation}}}",magnitude)}})}}'
            )
            return Expression(rendered, 'str')
    _display_protocol(emitter,node,value.kind,False,set())
    emitter.model.formatting_required=True
    if tag in {'int','bool','int_bool'}:
        number=emitter.number(value);shown=emitter.show(value,node)
        formatted=f'native_format_integer(&({number}),&({spec}))'
        rename='.map_err(|message|message.replace("for object of type \'int\'","for object of type \'bool\'"))'
        if tag=='bool':formatted+=rename
        elif tag=='int_bool':
            bound=Expression('native_format_scalar',value.kind)
            formatted=(f'{{let native_format_scalar={emitter.scalar(value).code};let native_format_bool=matches!(native_format_scalar,NativeScalar::Bool(_));'
                f'native_format_integer(&({emitter.number(bound)}),&({spec})).map_err(|message|if native_format_bool{{message.replace("for object of type \'int\'","for object of type \'bool\'")}}else{{message}})}}')
        code=f'if ({spec}).is_empty(){{{shown}}}else{{'+emitter.at(formatted,node)+'}'
    elif tag=='wide':
        shown=emitter.show(value,node)
        # Decimal presentations obey the digit limit first, as in CPython.
        decimal=f'!({spec}).ends_with(|c:char|"xXobc".contains(c))'
        formatted=emitter.at(f'({value.code}).format_integer(&({spec})).and_then(|text|text.ok_or_else(||"ValueError: floating presentation of an exact wide integer is not supported".to_owned()))',node)
        code=f'if ({spec}).is_empty(){{{shown}}}else{{if {decimal}{{let _={shown};}}{formatted}}}'
    elif tag=='float':code=emitter.at(f'native_format_float({emitter.scalar(value).code},&({spec}))',node)
    elif tag=='str':code=emitter.at(f'native_format_string(&({value.code}),&({spec}))',node)
    else:
        name=_type_name(emitter,value,node)
        failure=_error(emitter,node,'str',f'format!("TypeError: unsupported format string passed to {{}}.__format__",{name})').code
        if tag=='object'and isinstance(specification.constant,str)and specification.constant:return Expression(failure,'str')
        shown=emitter.show(value,node)
        return Expression(f'if ({spec}).is_empty(){{NativeText::from({shown})}}else{{{failure}}}','str')
    return Expression(f'NativeText::from({code})','str')


def emit_builtin(emitter,node,name,arguments,keywords,wanted):
    from .native_classes import Expression
    if name in {'repr','ascii'}:return conversion(emitter,node,arguments[0],114 if name=='repr'else 97)
    specification=arguments[1]if len(arguments)>1 else Expression('NativeText::new()','str','')
    if (name=='format'and len(arguments)==len(node.args)and len(node.args)>1
            and not any(isinstance(argument,ast.Starred)for argument in node.args)
            and isinstance(node.args[1],ast.Constant)and isinstance(node.args[1].value,str)):
        specification=Expression(specification.code,specification.kind,node.args[1].value)
    return format_value(emitter,node,arguments[0],specification)


def runtime(model):
    result=[]
    from .native_source_display import runtime as display_runtime
    result.append(display_runtime(model))
    if getattr(model,'formatting_required',False):result.append(_helpers(model.integer,model.string_mode))
    if getattr(model,'format_ascii_required',False):result.append(ASCII)
    if getattr(model,'format_ascii_codepoint_required',False):result.append(ASCII_CODEPOINT)
    from .native_dynamic_text_format import runtime as dynamic_text_format_runtime
    result.append(dynamic_text_format_runtime(model))
    return '\n'.join(result)


@lru_cache(maxsize=6)
def _helpers(integer,string_mode):
    runtime=files('py2fastrust').joinpath('runtime')
    text=runtime.joinpath('text.rs').read_text(encoding='utf-8')
    source=text[text.index('struct TextFormatSpec {'):text.index('\nimpl Runtime {\n    fn text_format_value',text.index('struct TextFormatSpec {'))]
    source=source.replace('PyResult<','Result<').replace('Result<Self>','Result<Self,String>').replace('Result<Option<usize>>','Result<Option<usize>,String>').replace('Result<String>','Result<String,String>')
    source=source.replace('pyerr(', 'native_format_error(').replace('Int::decimal_digit(*ch)','native_format_digit(*ch)')
    source=source.replace('.checked_add(digit as usize)).ok_or_else(','.checked_add(digit as usize)).filter(|value|*value<=isize::MAX as usize).ok_or_else(')
    source=source.replace('_ => format!("{:?}", magnitude),','_ => native_float_text(magnitude),')
    source=source.replace('struct TextFormatSpec','struct NativeFormatSpec').replace('impl TextFormatSpec','impl NativeFormatSpec').replace('&TextFormatSpec','&NativeFormatSpec')
    data=runtime.joinpath('integer.rs').read_text(encoding='utf-8')
    body=data[data.index('    fn format_integer('):data.index('    fn bit_length(',data.index('    fn format_integer('))]
    body=body.replace('    fn format_integer(&self, spec: &str)','fn native_format_integral(value: &NativeInt, spec: &str)').replace('Self::format_digit','native_format_digit').replace('self.to_string()','value.to_string()').replace('self.is_negative()','value.is_negative()'if integer=='bigint'else'*value<0').replace('self\n                .to_i128()','value\n                .to_i128()'if integer=='bigint'else'Some(*value as i128)').replace("self.unsigned_radix(base, kind == 'X')","value.unsigned_radix(base, kind == 'X')"if integer=='bigint'else"native_format_radix(*value,base,kind=='X')")
    body=body.replace('return Err("ValueError: Invalid format specifier for object of type \'int\'".into());', 'return Err(format!("ValueError: Invalid format specifier \'{spec}\' for object of type \'int\'"));')
    as_float='value.to_f64()'if integer=='bigint'else'*value as f64'
    digit="fn native_format_digit(value:char)->Option<usize>{value.to_digit(10).map(|value|value as usize)}"
    if string_mode=='unicode':
        zeroes=re.search(r'fn decimal_digit\(.*?const ZEROES:\s*&\[u32\]\s*=\s*&\[(.*?)\];',data,re.S)[1]
        digit='const NATIVE_FORMAT_ZEROES:&[u32]=&['+zeroes+'];\n'+r'''
fn native_format_digit(value:char)->Option<usize>{let code=value as u32;if code<128{return if value.is_ascii_digit(){Some((code-48)as usize)}else{None}}let index=NATIVE_FORMAT_ZEROES.partition_point(|&zero|zero<=code);if index==0{return None}let digit=code-NATIVE_FORMAT_ZEROES[index-1];(digit<10).then_some(digit as usize)}
'''
    radix=''if integer=='bigint'else r'''
fn native_format_radix(value:NativeInt,base:u32,uppercase:bool)->String{
    let mut value=(value as i128).unsigned_abs();let mut digits=Vec::new();
    loop{let digit=(value%base as u128)as u8;digits.push(if digit<10{b'0'+digit}else{(if uppercase{b'A'}else{b'a'})+digit-10});value/=base as u128;if value==0{break}}
    digits.reverse();String::from_utf8(digits).unwrap()
}
'''
    return source+'\n'+body+'\n'+FOOTER.replace('FORMAT_FLOAT',as_float)+'\n'+digit+'\n'+radix


FOOTER=r'''
fn native_format_error(kind:&str,message:impl std::fmt::Display)->String{format!("{kind}: {message}")}
fn native_format_integer(value:&NativeInt,spec:&str)->Result<String,String>{
    if let Some(result)=native_format_integral(value,spec)?{return Ok(result)}
    let value=FORMAT_FLOAT;
    if !value.is_finite(){return Err("OverflowError: int too large to convert to float".into())}
    native_format_float(value,spec)
}
fn native_format_float(value:f64,spec:&str)->Result<String,String>{
    if spec.is_empty(){return Ok(native_float_text(value))}
    text_format_float(value,&NativeFormatSpec::parse(spec,true).map_err(|message|native_format_parse_error(message,"float"))?)
}
fn native_format_parse_error(message:String,kind:&str)->String{if message.starts_with("ValueError: Invalid format specifier '"){format!("{message} for object of type '{kind}'")}else{message}}
fn native_format_string(value:&str,spec:&str)->Result<String,String>{
    let options=NativeFormatSpec::parse(spec,false).map_err(|message|native_format_parse_error(message,"str"))?;
    if let Some(code)=options.presentation{if code!='s'{return Err(format!("ValueError: Unknown format code '{}' for object of type 'str'",(if (33..128).contains(&(code as u32)){code.to_string()}else{format!("\\x{:x}",code as u32)})))}}
    if options.sign.is_some(){return Err("ValueError: Sign not allowed in string format specifier".into())}
    if options.negative_zero{return Err("ValueError: Negative zero coercion (z) not allowed in string format specifier".into())}
    if options.alternate{return Err("ValueError: Alternate form (#) not allowed in string format specifier".into())}
    if let Some(group)=options.integer_group{return Err(format!("ValueError: Cannot specify '{group}' with 's'."))}
    if options.align=='='{return Err("ValueError: '=' alignment not allowed in string format specifier".into())}
    let text=if let Some(precision)=options.precision{value.chars().take(precision).collect()}else{value.to_owned()};
    text_format_pad(text,&options,0)
}
'''


ASCII=r'''
fn native_format_ascii(value:&str)->String{
    let mut output=String::new();for character in value.chars(){let code=character as u32;if code<128{output.push(character)}else if code<=255{output.push_str(&format!("\\x{code:02x}"))}else if code<=65535{output.push_str(&format!("\\u{code:04x}"))}else{output.push_str(&format!("\\U{code:08x}"))}}output
}
'''


ASCII_CODEPOINT=r'''
fn native_format_ascii_codepoint(code:u32)->String{
    match code{
        9=>"'\\t'".to_owned(),
        10=>"'\\n'".to_owned(),
        13=>"'\\r'".to_owned(),
        39=>"\"'\"".to_owned(),
        92=>"'\\\\'".to_owned(),
        32..=126=>format!("'{}'",code as u8 as char),
        0..=255=>format!("'\\x{code:02x}'"),
        256..=65535=>format!("'\\u{code:04x}'"),
        _=>format!("'\\U{code:08x}'"),
    }
}
'''
