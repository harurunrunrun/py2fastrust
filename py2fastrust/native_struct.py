"""Compile literal standard struct layouts into fixed Rust byte operations."""
import ast
from dataclasses import dataclass
import struct

from .native_types import EMPTY, EmptyType, alternatives, tuple_code


INTEGER_TYPES={
    'b':'i8','B':'u8','h':'i16','H':'u16','i':'i32','I':'u32',
    'l':'i32','L':'u32','q':'i64','Q':'u64',
}
ORDER={'<':'le','>':'be','!':'be','=':'ne'}
NUMBERS=frozenset({'int','bool','int_bool'})
ASCII_SPACE=frozenset(' \t\n\r\v\f')


@dataclass(frozen=True)
class Field:
    code:str
    offset:int
    width:int

    @property
    def kind(self):
        if self.code=='?':return 'bool'
        if self.code=='s':return 'bytes'
        return 'int'


@dataclass
class Layout:
    result:object
    size:int=0
    endian:str=''
    fields:tuple=()
    error:str|None=None


def _layout(text,size,node):
    from .native_classes import ClassUnsupported
    fields=[];offset=0;count=None
    for code in text[1:]:
        if code in ASCII_SPACE:continue
        if '0'<=code<='9':
            count=(count or 0)*10+ord(code)-ord('0')
            continue
        repeats=1 if count is None else count
        count=None
        if code=='x':
            offset+=repeats
            continue
        if code=='s':
            fields.append(Field(code,offset,repeats))
            offset+=repeats
            continue
        if code!='?' and code not in INTEGER_TYPES:
            raise ClassUnsupported(node,f'struct field {code!r} needs its binary representation protocol',
                                   proof='typed struct field')
        if repeats+len(fields)>256:
            raise ClassUnsupported(node,'struct layout needs a runtime-sized record representation',
                                   proof='small fixed struct field layout')
        width=1 if code=='?' else int(INTEGER_TYPES[code][1:])//8
        for _ in range(repeats):
            fields.append(Field(code,offset,width))
            offset+=width
    assert offset==size
    return tuple(fields)


class StructAdapter:
    NAMES=frozenset({'pack','unpack','calcsize'})
    EXCEPTION_BASES={'struct.error':'Exception'}

    @staticmethod
    def analyze(model,plan,node,identity,metadata,positional,keywords,environment,*,factory):
        from .native_bytearray import BYTEARRAY
        from .native_classes import Cell,ClassUnsupported,shape
        operation=identity.name
        if keywords or not positional or operation!='pack' and len(positional)!=(2 if operation=='unpack' else 1):
            raise ClassUnsupported(node,'struct '+operation+' needs its canonical positional signature',
                                   proof='struct argument binding')
        format_node=metadata.positional[0].expression
        if not isinstance(format_node,ast.Constant) or type(format_node.value) is not str:
            raise ClassUnsupported(format_node,'dynamic struct layouts need a runtime format parser and result schema',
                                   proof='literal struct layout')
        text=format_node.value
        model.exceptions.require(node)
        try:
            size=struct.calcsize(text)
        except struct.error as error:
            return Layout(factory(EMPTY),error='struct.error: '+str(error))
        if text[:1] not in ORDER:
            raise ClassUnsupported(format_node,'struct layout needs an explicit standard byte order (<, >, !, or =); '
                                   'target-specific C alignment is not represented',
                                   proof='portable standard struct layout')
        if operation=='calcsize':return Layout(factory('int'),size)
        fields=_layout(text,size,format_node)
        if operation=='pack' and len(positional)!=len(fields)+1:
            return Layout(factory(EMPTY),error=f'struct.error: pack expected {len(fields)} items for packing (got {len(positional)-1})')
        options=([{'bytes',BYTEARRAY}] if operation=='unpack' else
                 [({'bytes',BYTEARRAY} if field.code=='s' else
                   NUMBERS|{'none','bytes','str','float'} if field.code=='?' else NUMBERS)
                  for field in fields])
        for argument,supported in zip(positional[1:],options):
            kind=shape(argument)
            for part in alternatives(kind):
                if part is None and not model.final or isinstance(part,EmptyType):continue
                if part not in supported:
                    raise ClassUnsupported(node,'struct '+operation+' argument needs a supported binary conversion or buffer protocol',
                                           types=(('argument',part),),proof='typed struct value or byte buffer')
        result=factory('bytes') if operation=='pack' else Cell('tuple',tuple(Cell(field.kind) for field in fields))
        return Layout(result,size,ORDER[text[0]],fields)

    @staticmethod
    def emit(emitter,node,identity,record,positional,keywords):
        from .native import _string
        from .native_class_builtins import _error
        from .native_classes import Expression,shape
        if record.error:
            return _error(emitter,node,shape(record.result),_string(record.error)+'.to_owned()')
        if identity.name=='calcsize':return Expression(emitter.literal(record.size),'int')
        if identity.name=='pack':return Expression(_pack(emitter,node,record,positional[1:]),'bytes')
        return Expression(_unpack(emitter,node,record,positional[1]),shape(record.result))


def _buffer(emitter,value,render):
    from .native_bytearray import BYTEARRAY
    from .native_unions import project
    def branch(kind,code):
        buffer=emitter.fresh()
        read=f'({code}).0.borrow()' if kind==BYTEARRAY else code
        return f'{{let {buffer}={read};'+render(buffer)+'}'
    return project(value.kind,value.code,branch)


def _pack(emitter,node,record,values):
    from .native import _string
    from .native_classes import ClassUnsupported
    if record.size>0x7fff_ffff:
        raise ClassUnsupported(node,'this struct format needs a target-sized checked byte allocation',
                               proof='portable bounded byte allocation size')
    output=emitter.fresh()
    body=f'let mut {output}:Vec<u8>=Vec::new();'
    body+=emitter.at(f'{output}.try_reserve_exact({record.size}).map_err(|_|"MemoryError: ".to_owned())',node)+';'
    body+=f'{output}.resize({record.size},0);'
    for field,value in zip(record.fields,values):
        lo,hi=field.offset,field.offset+field.width
        if field.code=='s':
            def copy(buffer):
                length=emitter.fresh()
                return (f'let {length}={buffer}.len().min({field.width});'
                        f'{output}[{lo}..{lo}+{length}].copy_from_slice(&{buffer}[..{length}]);')
            body+=_buffer(emitter,value,copy)
        elif field.code=='?':
            body+=f'{output}[{lo}]={emitter.truth(value,node)} as u8;'
        else:
            kind=INTEGER_TYPES[field.code]
            bits=8*field.width
            low,high=(-(2**(bits-1)),2**(bits-1)-1) if kind.startswith('i') else (0,2**bits-1)
            number=emitter.number(value)
            parsed=(f'({number}).to_i128().and_then(|value|{kind}::try_from(value).ok())'
                    if emitter.model.integer=='bigint' else f'{kind}::try_from({number}).ok()')
            message=_string(f"struct.error: {field.code!r} format requires {low} <= number <= {high}")
            parsed=emitter.at(f'{parsed}.ok_or_else(||{message}.to_owned())',node)
            body+=f'{output}[{lo}..{hi}].copy_from_slice(&({parsed}).to_{record.endian}_bytes());'
    return '{'+body+output+'}'


def _unpack(emitter,node,record,value):
    from .native import _string
    from .native_classes import shape
    def read(buffer):
        message=_string(f'struct.error: unpack requires a buffer of {record.size} bytes')
        wanted=emitter.rust_type(shape(record.result))
        bad=emitter.at(f'Err::<{wanted},String>({message}.to_owned())',node)
        parts=[]
        for field in record.fields:
            lo,hi=field.offset,field.offset+field.width
            if field.code=='?':parts.append(f'{buffer}[{lo}]!=0')
            elif field.code=='s':parts.append(f'{buffer}[{lo}..{hi}].to_vec()')
            else:
                raw=f'{INTEGER_TYPES[field.code]}::from_{record.endian}_bytes({buffer}[{lo}..{hi}].try_into().unwrap())'
                parts.append(f'Int::from_i128({raw} as i128)' if emitter.model.integer=='bigint' else f'({raw} as NativeInt)')
        return f'if {buffer}.len()!={record.size}{{{bad}}}else{{'+tuple_code(parts)+'}'
    return _buffer(emitter,value,read)
