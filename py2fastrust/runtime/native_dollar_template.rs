fn native_dollar_placeholder(text:&str) -> Option<(&str,usize)> {
    let braced = text.starts_with('{');
    let name = if braced { &text[1..] } else { text };
    let first = *name.as_bytes().first()?;
    if !first.is_ascii_alphabetic() && first != b'_' { return None; }
    let length = name.bytes().take_while(|byte|byte.is_ascii_alphanumeric() || *byte == b'_').count();
    if braced && name.as_bytes().get(length) != Some(&b'}') { return None; }
    Some((&name[..length],length + if braced { 2 } else { 0 }))
}

fn native_dollar_position(prefix:&str) -> (usize,usize) {
    let mut line = 1;
    let mut column = 1;
    let mut chars = prefix.chars().peekable();
    while let Some(ch) = chars.next() {
        if matches!(ch,'\r'|'\n'|'\x0b'|'\x0c'|'\x1c'|'\x1d'|'\x1e'|'\u{85}'|'\u{2028}'|'\u{2029}') {
            if ch == '\r' && chars.peek() == Some(&'\n') { chars.next(); }
            line += 1;
            column = 1;
        } else {
            column += 1;
        }
    }
    (line,column)
}

fn native_dollar_substitute(
    template:&str,
    safe:bool,
    mut field:impl FnMut(&str)->Result<Option<String>,NativeError>,
    error:impl Fn(String)->NativeError,
) -> Result<String,NativeError> {
    let mut result = String::new();
    let mut start = 0;
    while let Some(position) = template[start..].find('$') {
        let dollar = start + position;
        result.push_str(&template[start..dollar]);
        let suffix = &template[dollar + 1..];
        if suffix.starts_with('$') {
            result.push('$');
            start = dollar + 2;
        } else if let Some((name,length)) = native_dollar_placeholder(suffix) {
            start = dollar + 1 + length;
            if let Some(text) = field(name)? {
                result.push_str(&text);
            } else if safe {
                result.push_str(&template[dollar..start]);
            } else {
                return Err(error(format!("KeyError: '{name}'")));
            }
        } else if safe {
            result.push('$');
            start = dollar + 1;
        } else {
            let (line,column) = native_dollar_position(&template[..dollar]);
            return Err(error(format!("ValueError: Invalid placeholder in string: line {line}, col {column}")));
        }
    }
    result.push_str(&template[start..]);
    Ok(result)
}
