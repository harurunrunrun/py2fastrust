"""Parse runtime format text over a closed, statically typed argument list."""

SCALARS = frozenset({'bool', 'int', 'int_bool', 'wide', 'float', 'str', 'bytes', 'none'})


def analyze(model, plan, node, arguments, keywords):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives

    kind_list = [shape(value) for value in arguments] + [shape(value) for _, value in keywords]
    for kind in kind_list:
        if kind is None and not model.final:
            return model.cell(plan, node, 'str')
        if not alternatives(kind) or any(part not in SCALARS for part in alternatives(kind)):
            raise ClassUnsupported(node, 'str.format with a nonliteral template needs a closed builtin scalar argument; dynamic descriptor or container field traversal is not implemented',
                                   types=(('format argument', kind),), proof='runtime format root representation')
    model.__dict__.setdefault('text_format_sites', {})[(plan.index, id(node))] = 'dynamic'
    return model.cell(plan, node, 'str')


def emit(emitter, node, receiver, arguments, keywords, wanted):
    from .native import _string
    from .native_classes import Expression
    from .native_formatting import conversion, format_value

    model = emitter.model
    model.dynamic_text_format_required = True
    model.formatting_required = True
    model.string_repr_required = True
    values = [*arguments, *keywords.values()]
    prefix, error, key, convert, render = (emitter.fresh() for _ in range(5))
    root, spec, mode = (emitter.fresh() for _ in range(3))
    lookup = ''.join(f'{_string(name)}=>Some({index}),' for index, name in enumerate(keywords, len(arguments)))
    convert_arms = []
    render_arms = []
    for index, value in enumerate(values):
        conversions = ''.join(f"'{character}'=>{conversion(emitter,node,value,ord(character)).code}," for character in 'sra')
        convert_arms.append(f'{index}=>match {mode}{{{conversions}_=>unreachable!()}},')
        rendered = format_value(emitter, node, value, Expression(spec, 'str')).code
        render_arms.append(f'{index}=>{rendered},')

    def closure(parameters, subject, arms):
        # An empty argument list never reaches a formatting dispatch.
        body = f'Ok(match {subject}{{{"".join(arms)}_=>unreachable!()}})' if arms else 'unreachable!()'
        return f'|{parameters}|->ClassResult<NativeText>{{{body}}};'

    code = (f'{{let {prefix}=&({receiver.code});'
            f'let {error}=|message|native_at::<()>(Err(message),{node.lineno},{emitter.location_code()}).unwrap_err();'
            f'let {key}=|name:&str|match name{{{lookup}_=>None}};'
            f'let {convert}=' + closure(f'{root},{mode}', root, convert_arms)
            + f'let {render}=' + closure(f'{root},{spec}:NativeText', root, render_arms)
            + f'native_dynamic_format({prefix}.as_str(),{len(arguments)},&{key},&{convert},&{render},&{error})?}}')
    return Expression(code, 'str')


def runtime(model):
    return RUNTIME if getattr(model, 'dynamic_text_format_required', False) else ''


RUNTIME = r'''
struct NativeTemplateField<'a>{
    name:&'a str,
    conversion:Option<char>,
    spec:&'a str,
    end:usize,
}

fn native_template_field(text:&str,start:usize)->Result<NativeTemplateField<'_>,String>{
    let bytes=text.as_bytes();
    let mut cursor=start;
    while let Some(&byte)=bytes.get(cursor){
        match byte{
            b'}'|b':'|b'!'=>break,
            b'{'=>return Err("ValueError: unexpected '{' in field name".to_owned()),
            b'['=>{
                cursor+=1;
                while cursor<bytes.len()&&bytes[cursor]!=b']'{cursor+=1;}
                if cursor==bytes.len(){break;}
            }
            _=>{}
        }
        cursor+=1;
    }
    if cursor==bytes.len(){return Err("ValueError: expected '}' before end of string".to_owned());}
    let name=&text[start..cursor];
    let mut conversion=None;
    if bytes[cursor]==b'!'{
        cursor+=1;
        let character=text[cursor..].chars().next()
            .ok_or_else(||"ValueError: end of string while looking for conversion specifier".to_owned())?;
        cursor+=character.len_utf8();
        if character!='\0'{conversion=Some(character);}
        if bytes.get(cursor).is_some_and(|&byte|byte!=b':'&&byte!=b'}'){
            return Err("ValueError: expected ':' after conversion specifier".to_owned());
        }
    }
    if bytes.get(cursor)==Some(&b'}'){
        return Ok(NativeTemplateField{name,conversion,spec:"",end:cursor+1});
    }
    if bytes.get(cursor)==Some(&b':'){
        cursor+=1;
        let spec_start=cursor;
        let mut nested=0usize;
        while let Some(&byte)=bytes.get(cursor){
            if byte==b'{'{nested+=1;}
            if byte==b'}'{
                if nested==0{return Ok(NativeTemplateField{name,conversion,spec:&text[spec_start..cursor],end:cursor+1});}
                nested-=1;
            }
            cursor+=1;
        }
    }
    Err("ValueError: unmatched '{' in format spec".to_owned())
}

fn native_template_index(root:&str)->Result<Option<usize>,String>{
    let mut index=0usize;
    for character in root.chars(){
        let Some(digit)=native_format_digit(character) else {return Ok(None);};
        index=index.checked_mul(10).and_then(|value|value.checked_add(digit))
            .filter(|&value|value<=isize::MAX as usize)
            .ok_or_else(||"ValueError: Too many decimal digits in format string".to_owned())?;
    }
    Ok(Some(index))
}

fn native_dynamic_format(
    template:&str,
    positional:usize,
    keyword:&impl Fn(&str)->Option<usize>,
    convert:&impl Fn(usize,char)->ClassResult<NativeText>,
    render:&impl Fn(usize,NativeText)->ClassResult<NativeText>,
    error:&impl Fn(String)->NativeError,
)->ClassResult<NativeText>{
    struct Context<'a,K,C,R,E>{positional:usize,keyword:&'a K,convert:&'a C,render:&'a R,error:&'a E}
    impl<K,C,R,E> Context<'_,K,C,R,E>
    where K:Fn(&str)->Option<usize>, C:Fn(usize,char)->ClassResult<NativeText>,
          R:Fn(usize,NativeText)->ClassResult<NativeText>, E:Fn(String)->NativeError {
        fn field_index(&self,name:&str,numbering:&mut Option<usize>)->Result<usize,String>{
            let root=name.split(['.','[']).next().unwrap_or("");
            let index=if root.is_empty(){
                let current=numbering.as_mut().ok_or_else(||
                    "ValueError: cannot switch from manual field specification to automatic field numbering".to_owned())?;
                let index=*current;
                *current+=1;
                index
            }else if let Some(index)=native_template_index(root)?{
                if numbering.is_some_and(|value|value!=0){
                    return Err("ValueError: cannot switch from automatic field numbering to manual field specification".to_owned());
                }
                *numbering=None;
                index
            }else{
                return (self.keyword)(root).ok_or_else(||format!("KeyError: {}",text_repr_str(root)));
            };
            if index<self.positional{Ok(index)}
            else{Err(format!("IndexError: Replacement index {index} out of range for positional args tuple"))}
        }

        fn expand(&self,text:&str,numbering:&mut Option<usize>,depth:u8)->ClassResult<NativeText>{
            let error=self.error;
            if depth==0{return Err(error("ValueError: Max string recursion exceeded".to_owned()));}
            let mut output=String::new();
            let bytes=text.as_bytes();
            let mut cursor=0;
            while let Some(offset)=bytes[cursor..].iter().position(|byte|matches!(byte,b'{'|b'}')){
                let brace=cursor+offset;
                output.push_str(&text[cursor..brace]);
                let byte=bytes[brace];
                if bytes.get(brace+1)==Some(&byte){
                    output.push(byte as char);
                    cursor=brace+2;
                    continue;
                }
                if byte==b'}'||brace+1==bytes.len(){
                    return Err(error(format!("ValueError: Single '{}' encountered in format string",byte as char)));
                }
                let field=native_template_field(text,brace+1).map_err(error)?;
                let index=self.field_index(field.name,numbering).map_err(error)?;
                if field.name.contains(['.','[']){
                    return Err(error("NotImplementedError: str.format with a runtime template cannot traverse an attribute or subscript field".to_owned()));
                }
                let converted=match field.conversion{
                    Some(mode @ ('s'|'r'|'a'))=>Some((self.convert)(index,mode)?),
                    Some(mode)=>{
                        let display=if ('!'..='~').contains(&mode){mode.to_string()}else{format!("\\x{:x}",mode as u32)};
                        return Err(error(format!("ValueError: Unknown conversion specifier {display}")));
                    }
                    None=>None,
                };
                let spec=if field.spec.contains(['{','}']){
                    self.expand(field.spec,numbering,depth-1)?
                }else{NativeText::from(field.spec)};
                let value=if let Some(value)=converted{
                    NativeText::from(native_format_string(value.as_str(),spec.as_str()).map_err(error)?)
                }else{(self.render)(index,spec)?};
                output.push_str(value.as_str());
                cursor=field.end;
            }
            output.push_str(&text[cursor..]);
            Ok(NativeText::from(output))
        }
    }
    Context{positional,keyword,convert,render,error}.expand(template,&mut Some(0),2)
}
'''
