"""Unicode-mode str case conversion following Objects/unicodeobject.c (3.14, Unicode 16.0.0).

lower/upper/title use the full (SpecialCasing) mappings; casefold uses the
full case folding. Capital sigma lowercases to final sigma in the context
\\p{cased}\\p{case-ignorable}* U+03A3 !(\\p{case-ignorable}*\\p{cased}), as
CPython's final_sigma does, for lower, swapcase, capitalize and title.
swapcase converts Uppercase characters to lower and Lowercase ones to upper;
capitalize titlecases the first character and lowercases the rest; title
titlecases a character unless the previous one is cased.

The mapping and Case_Ignorable tables are generated from the converting
CPython, which must use Unicode 16.0.0 like the pinned property tables.
"""
from functools import lru_cache

MODES = {'lower': 0, 'upper': 1, 'casefold': 2, 'swapcase': 3, 'capitalize': 4, 'title': 5}


def supported():
    import unicodedata
    return unicodedata.unidata_version == '16.0.0'


def _escape(text):
    return '"' + ''.join('\\u{%x}' % ord(c) for c in text) + '"'


@lru_cache(maxsize=None)
def _generated():
    pieces = []
    for name, method in (('LOWER', str.lower), ('UPPER', str.upper), ('TITLE', str.title)):
        rows = [(code, method(chr(code))) for code in range(0x110000) if 0xD800 > code or code > 0xDFFF]
        rows = [(code, mapped) for code, mapped in rows if mapped != chr(code)]
        pieces.append('const NATIVE_CASE_MAP_' + name + ':&[(u32,&str)]=&[' + ','.join('(0x%x,%s)' % (code, _escape(mapped)) for code, mapped in rows) + '];')
    ranges = []
    start = None
    for code in range(0x110001):
        ignorable = False
        if code < 0x110000 and not 0xD800 <= code <= 0xDFFF:
            c = chr(code)
            ignorable = ('A' + c + 'Σ').lower()[-1] == 'ς' and ('1' + c + 'Σ').lower()[-1] == 'σ'
        if ignorable and start is None:start = code
        if not ignorable and start is not None:
            ranges.append((start, code - 1));start = None
    pieces.append('const NATIVE_CASE_IGNORABLE:&[(u32,u32)]=&[' + ','.join('(0x%x,0x%x)' % pair for pair in ranges) + '];')
    return '\n'.join(pieces)


def _pinned(name):
    from .native_text_predicates import _table
    return _table(name).replace('NATIVE_PRED_TABLE_' + name, 'NATIVE_CASE_PROP_' + name)


@lru_cache(maxsize=None)
def _casefold():
    import re
    from importlib.resources import files
    source = files('py2fastrust').joinpath('runtime', 'text.rs').read_text(encoding='utf-8')
    found = re.search(r'const TEXT_CASEFOLD:\s*&\[\(u32,\s*&str\)\]\s*=\s*&\[.*?\n\];', source, re.S)
    return found.group().replace('TEXT_CASEFOLD', 'NATIVE_CASE_FOLD')


RUNTIME = r'''
fn native_case_map(table:&[(u32,&'static str)],code:u32)->Option<&'static str>{
    table.binary_search_by_key(&code,|(key,_)|*key).ok().map(|index|table[index].1)
}
fn native_case_property(ranges:&[(u32,u32)],code:u32)->bool{
    let index=ranges.partition_point(|(_,last)|*last<code);
    ranges.get(index).is_some_and(|(first,_)|*first<=code)
}
fn native_case_final_sigma(chars:&[char],index:usize)->bool{
    let mut j=index;let mut before=None;
    while j>0{j-=1;let c=chars[j] as u32;if !native_case_property(NATIVE_CASE_IGNORABLE,c){before=Some(c);break;}}
    if !before.is_some_and(|c|native_case_property(NATIVE_CASE_PROP_CASED,c)){return false;}
    for &c in &chars[index+1..]{let c=c as u32;if !native_case_property(NATIVE_CASE_IGNORABLE,c){return !native_case_property(NATIVE_CASE_PROP_CASED,c);}}
    true
}
fn native_case_push(out:&mut String,table:&[(u32,&'static str)],c:char){
    match native_case_map(table,c as u32){Some(mapped)=>out.push_str(mapped),None=>out.push(c)}
}
fn native_case_lower(out:&mut String,chars:&[char],index:usize){
    if chars[index]=='\u{3a3}'{out.push(if native_case_final_sigma(chars,index){'\u{3c2}'}else{'\u{3c3}'});}
    else{native_case_push(out,NATIVE_CASE_MAP_LOWER,chars[index]);}
}
fn native_unicode_case(text:&str,mode:u8)->String{
    let chars:Vec<char>=text.chars().collect();let mut out=String::with_capacity(text.len());let mut previous=false;
    for index in 0..chars.len(){
        let c=chars[index];
        match mode{
            0=>native_case_lower(&mut out,&chars,index),
            1=>native_case_push(&mut out,NATIVE_CASE_MAP_UPPER,c),
            2=>native_case_push(&mut out,NATIVE_CASE_FOLD,c),
            3=>{if native_case_property(NATIVE_CASE_PROP_UPPER,c as u32){native_case_lower(&mut out,&chars,index);}
                else if native_case_property(NATIVE_CASE_PROP_LOWER,c as u32){native_case_push(&mut out,NATIVE_CASE_MAP_UPPER,c);}
                else{out.push(c);}}
            4=>{if index==0{native_case_push(&mut out,NATIVE_CASE_MAP_TITLE,c);}else{native_case_lower(&mut out,&chars,index);}}
            _=>{if previous{native_case_lower(&mut out,&chars,index);}else{native_case_push(&mut out,NATIVE_CASE_MAP_TITLE,c);}
                previous=native_case_property(NATIVE_CASE_PROP_CASED,c as u32);}
        }
    }
    out
}
'''


def runtime(model):
    if not getattr(model, 'unicode_case_required', False):return ''
    return '\n'.join([_generated(), _pinned('CASED'), _pinned('UPPER'), _pinned('LOWER'), _casefold(), RUNTIME])


def emit(emitter, text, name):
    emitter.model.unicode_case_required = True
    return 'NativeText::from(native_unicode_case((' + text + ').as_str(),' + str(MODES[name]) + '))'
