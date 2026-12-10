"""Canonical array constructors and concrete numeric buffer operations."""
import ast
from dataclasses import dataclass

from .native_types import EMPTY,ListType,alternatives

C_TYPES={'b':'i8','B':'u8','h':'std::os::raw::c_short','H':'std::os::raw::c_ushort',
         'i':'std::os::raw::c_int','I':'std::os::raw::c_uint','l':'std::os::raw::c_long',
         'L':'std::os::raw::c_ulong','q':'i64','Q':'u64','f':'f32','d':'f64','w':'u32'}


@dataclass(frozen=True)
class ArrayType:
    code:str
    _native_array=True
    _native_stored_reference=True
    _native_reference_cloneable=True
    _native_owned_kinds=()
    _native_python_type_name='array.array'

    @property
    def _native_kind_tag(self):return 'array_'+self.code
    @property
    def element(self):return 'float'if self.code in 'fd'else'str'if self.code=='w'else'int'
    @property
    def rust(self):return 'ClassArray_'+self.code
    @property
    def raw(self):return C_TYPES[self.code]



def array_kind(kind):
    parts=alternatives(kind)
    return bool(parts)and all(isinstance(part,ArrayType)for part in parts)


def element_kind(kind):
    from .native_types import union_type
    return union_type(*(part.element for part in alternatives(kind)))


def retain(model,kind):
    if not hasattr(model,'native_array_codes'):model.native_array_codes=set()
    model.native_array_codes.add(kind.code)
    if kind.element=='float':model.formatting_required=True
    # Unicode arrays render through the str repr (array('w', '...')).
    if kind.code=='w':model.string_repr_required=True
    return kind


def unicode_array(kind):
    """True when some alternative is a 'w' array, whose reads can raise (invalid code points)."""
    from .native_types import ListType,TupleType
    for part in alternatives(kind)or(kind,):
        if isinstance(part,ArrayType)and part.code=='w':return True
        if isinstance(part,ListType)and unicode_array(part.element):return True
        if isinstance(part,TupleType)and any(unicode_array(field)for field in part.fields):return True
    return False


@dataclass
class ArrayCall:
    result:object
    kind:object=None
    error:str|None=None
    source:object=None


def literal_typecode(model, plan, expression):
    """Read a literal or a private lexical binding with one possible text value."""
    from .native_classes import ClassUnsupported

    if isinstance(expression, ast.Constant):
        return expression.value
    if isinstance(expression, ast.Name):
        unit = model.unit
        binding = unit.binding_for(expression)
        if binding is not None and binding.owner == model.lexical.scope(plan):
            owner = binding.owner
            module_binding = model.module_owner(owner)
            if not module_binding or (binding.name not in model.namespace.active and not unit.exec_units):
                cache = model.__dict__.setdefault('array_literal_typecodes', {})
                key = owner, binding.name
                if key not in cache:
                    cache[key] = binding_text(model, owner, binding.name)
                if cache[key] is not None:
                    return cache[key]
    raise ClassUnsupported(
        expression,
        'array typecode needs one proved text value to select its native C element layout',
        proof='static native array C element layout',
    )


def binding_text(model, owner, name):
    unit = model.unit
    writes = {
        binding.node for binding in model.iter_bindings()
        if binding.name == name and binding.owner == owner and binding.role != 'load'
    }
    if not writes:
        return None
    values = set()
    for target in model.iter_nodes():
        if unit.ordinal(target) not in writes:
            continue
        store = unit.parents.get(id(target))
        if not isinstance(target, ast.Name) or not isinstance(store, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
            return None
        if isinstance(store, ast.Assign) and target not in store.targets:
            return None
        if not isinstance(store.value, ast.Constant) or type(store.value.value) is not str:
            return None
        values.add(store.value.value)
        writes.remove(unit.ordinal(target))
    return next(iter(values)) if not writes and len(values) == 1 else None


class ArrayAdapter:
    NAMES=frozenset({'array'})
    TYPES=NAMES

    @staticmethod
    def match_type(emitter,node,value,name):
        from .native_unions import project,union_kind
        from .native_classes import Expression
        if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:ArrayAdapter.match_type(emitter,node,Expression(code,kind),name))
        return str(isinstance(value.kind,ArrayType)).lower()

    @staticmethod
    def analyze(model,plan,node,identity,normalized_call,positional,keywords,environment,*,factory):
        from .native_classes import ClassUnsupported,shape
        error=None
        if keywords:error='TypeError: array.array() takes no keyword arguments'
        elif not positional:error='TypeError: array() takes at least 1 argument (0 given)'
        elif len(positional)>2:error='TypeError: array() takes at most 2 arguments ('+str(len(positional))+' given)'
        if error:return ArrayCall(factory(EMPTY),error=error)
        expression=normalized_call.positional[0].expression
        code=literal_typecode(model,plan,expression)
        if not isinstance(code,str):
            names={type(None):'NoneType',bool:'bool',int:'int',float:'float',bytes:'bytes'}
            error='TypeError: array() argument 1 must be a unicode character, not '+names.get(type(code),type(code).__name__)
        elif len(code)!=1:error='TypeError: array() argument 1 must be a unicode character, not a string of length '+str(len(code))
        elif code=='u':
            raise ClassUnsupported(expression,"array typecode 'u' is deprecated (wchar_t storage with a DeprecationWarning); use 'w', which is implemented",proof='array wchar_t character storage')
        elif code not in C_TYPES:error='ValueError: bad typecode (must be b, B, u, w, h, H, i, I, l, L, q, Q, f or d)'
        if error:return ArrayCall(factory(EMPTY),error=error)
        kind=retain(model,ArrayType(code));record=ArrayCall(factory(kind),kind)
        if len(positional)==2:
            source=positional[1];tag=shape(source)
            if getattr(tag,'_native_bytearray',False):
                raise ClassUnsupported(node,'array construction from bytearray requires its raw bytes buffer rather than integer iteration; that mutable-buffer initializer is not implemented',proof='array constructor bytearray buffer export')
            if tag not in {'bytes','str'}:
                record.source=model.iterators.source(plan,node,source,('array_initializer',code),environment=environment)
                model.iterators.demand(plan,node,model.cell_for_kind(record.source),environment)
        return record

    @staticmethod
    def emit(emitter,node,identity,record,positional,keywords):
        from .native_classes import Expression
        from .native import _string
        if record.error:return error(emitter,node,EMPTY,_string(record.error)+'.to_owned()')
        kind=record.kind
        from .native_float_identity import enabled as float_identity_enabled
        if kind.element=='float'and float_identity_enabled(emitter.model):
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,'floating array reads create fresh Python float objects; the identity-preserving packed-array conversion adapter is not implemented',proof='floating array element identity')
        if len(positional)==1:return Expression(kind.rust+'(Rc::new(RefCell::new(Vec::new())))',kind)
        source=positional[1]
        if source.kind==kind:return emit_copy(emitter,node,source)
        if source.kind=='bytes':return Expression(emitter.at('class_array_'+str(ord(kind.code))+'_bytes(&'+source.code+')',node),kind)
        if source.kind=='str'and kind.code=='w':return Expression(emitter.at('class_array_119_from_text(&'+source.code+')',node),kind)
        if isinstance(source.kind,ArrayType)and source.kind.code=='w':
            return error(emitter,node,kind,_string('TypeError: cannot use a unicode array to initialize an array with typecode '+repr(kind.code))+'.to_owned()')
        if source.kind=='str':return error(emitter,node,kind,_string('TypeError: cannot use a str to initialize an array with typecode '+repr(kind.code))+'.to_owned()')
        return build_iterable(emitter,node,kind,source,record.source)


def error(emitter,node,kind,message):
    from .native_classes import Expression
    return Expression(emitter.at('Err::<'+emitter.rust_type(kind)+',String>('+message+')',node),kind)


def emit_copy(emitter,node,source):
    """Copy the selected packed buffer into independent storage of the same type."""
    from .native_classes import Expression
    from .native_unions import project

    def branch(kind,code):
        copied=emitter.at('class_array_'+str(ord(kind.code))+'_copy(&'+code+')',node)
        return emitter.coerce(Expression(copied,kind),source.kind,node)

    return Expression(project(source.kind,source.code,branch),source.kind)


def decode(emitter,kind,code,node):
    if kind.code=='w':return emitter.at('class_array_119_char('+code+')',node)
    if kind.element=='float':
        # C's float-to-double conversion quiets a signaling NaN; set the quiet bit
        # explicitly so optimized builds cannot carry the original payload through.
        if kind.code=='f':return '{let value=('+code+') as f64;if value.is_nan(){f64::from_bits(value.to_bits()|(1_u64<<51))}else{value}}'
        return '('+code+') as f64'
    return 'Int::from_i128(('+code+')as i128)'if emitter.model.integer=='bigint'else'('+code+')as NativeInt'


def pack(emitter,node,kind,value):
    from .native_classes import Expression,ClassUnsupported,domain
    from .native_unions import project,union_kind
    from .native_class_builtins import _type_name
    if union_kind(value.kind):return project(value.kind,value.code,lambda part,code:pack(emitter,node,kind,Expression(code,part)))
    from .native_types import EmptyType
    if isinstance(value.kind,EmptyType):return 'native_empty::<'+kind.raw+'>('+value.code+')'
    if kind.code=='w':
        if value.kind=='str':return emitter.at('class_array_119_pack_text(&('+value.code+'))',node)
        if domain(value.kind)=='object':
            raise ClassUnsupported(node,'unicode array items from instances need the str-subclass protocol; builtin str items are implemented',types=(('element',value.kind),),proof='array unicode item protocol')
        return emitter.at('Err::<u32,String>(format!("TypeError: array item must be a unicode character, not {}",'+_type_name(emitter,value,node)+'))',node)
    if value.kind in {'int','bool','int_bool'}:
        if kind.element=='float':
            from .native_float_constructor import frame_value
            return '('+frame_value(emitter,value,node)+')as '+kind.raw
        return emitter.at('class_array_'+str(ord(kind.code))+'_pack(&('+emitter.number(value)+'))',node)
    if kind.element=='float'and value.kind=='float':return '('+value.code+')as '+kind.raw
    if domain(value.kind)=='object':
        raise ClassUnsupported(node,'array element conversion needs this object\'s __index__ or __float__ protocol; custom numeric conversion for native array storage is not implemented',types=(('element',value.kind),),proof='array element numeric protocol')
    message=('format!("TypeError: must be real number, not {}",'+_type_name(emitter,value,node)+')'if kind.element=='float'else
             'format!("TypeError: \'{}\' object cannot be interpreted as an integer",'+_type_name(emitter,value,node)+')')
    return emitter.at('Err::<'+kind.raw+',String>('+message+')',node)


def build_iterable(emitter,node,kind,value,cursor_kind,*,append_to=None,atomic=False):
    from .native_classes import Expression
    cursor=emitter.model.iterators.construct(emitter,node,value,kind=cursor_kind)
    before,cursor=emitter.capture(cursor);result,item,converted=(emitter.fresh()for _ in range(3))
    setup=before
    if append_to is None or atomic:setup+='let '+result+'='+kind.rust+'(Rc::new(RefCell::new(Vec::new())));'
    else:setup+='let '+result+'=('+append_to.code+').clone();'
    pulled=emitter.model.iterators.pull(emitter,node,cursor)
    packed=pack(emitter,node,kind,Expression(item,pulled.kind))
    setup+='loop{let Some('+item+')=('+pulled.code+')else{break;};let '+converted+'='+packed+';'+emitter.at('class_array_'+str(ord(kind.code))+'_append_raw(&'+result+','+converted+')',node)+';}'
    if append_to is not None and atomic:setup+=emitter.at('class_array_'+str(ord(kind.code))+'_extend_raw(&'+append_to.code+',&'+result+')',node)+';'
    return Expression('{'+setup+(result if append_to is None else'()')+'}',kind if append_to is None else'none')


def indexed(model,plan,node,owner,index,environment,value=None):
    from .native_classes import shape
    kind=shape(owner)
    if not array_kind(kind):return None
    if not hasattr(model,'native_array_indices'):model.native_array_indices={}
    model.native_array_indices[plan.index,id(node)]=(model.flow_copy(owner),model.flow_copy(index))
    result=model.remember(plan,node,model.cell_for_kind(element_kind(kind)))if value is None else model.remember(plan,node,value)
    return result


def captured_store(model,plan,node,value,environment):
    if not isinstance(node,ast.Subscript):return False
    captured=getattr(model,'native_array_indices',{}).get((plan.index,id(node)))
    if captured is None:return False
    indexed(model,plan,node,*captured,environment,value)
    return True


def index_value(emitter,node,key):
    from .native_classes import ClassUnsupported,domain
    if key.kind in {'int','bool','int_bool'}:return emitter.number(key)
    if domain(key.kind)=='object':raise ClassUnsupported(node,'array index needs this object\'s __index__ protocol; native array indexing currently implements builtin integral keys and their builtin errors',types=(('index',key.kind),),proof='array index __index__ protocol')
    return emitter.at('Err::<NativeInt,String>("TypeError: array indices must be integers".to_owned())',node)


def emit_index(emitter,node,owner,key,wanted=None,value=None):
    from .native_classes import Expression
    kind=owner.kind
    from .native_unions import project,union_kind
    if not array_kind(kind):return None
    if union_kind(kind):
        return Expression(project(kind,owner.code,lambda part,code:emit_index(emitter,node,Expression(code,part),key,wanted,value).code),wanted or 'none')
    setup,index=emitter.capture(Expression(index_value(emitter,node,Expression('('+key.code+').clone()',key.kind)),'int'))
    offset=emitter.fresh();setup+='let '+offset+'='+emitter.at('class_array_'+str(ord(kind.code))+'_index(&'+owner.code+',&'+index.code+','+str(value is not None).lower()+')',node)+';'
    if value is None:
        raw=decode(emitter,kind,owner.code+'.0.borrow()['+offset+']',node)
        result=emitter.fresh();setup+='let '+result+'='+emitter.coerce(Expression(raw,kind.element),wanted,node)+';'
        return Expression('{'+setup+result+'}',wanted)
    raw=emitter.fresh();setup+='let '+raw+'='+pack(emitter,node,kind,value)+';'+owner.code+'.0.borrow_mut()['+offset+']='+raw+';'
    return Expression('{'+setup+'}', 'none')


def analyze_binary(model,plan,node,operator,left,right,*,identity=None):
    from .native_classes import shape,ClassUnsupported
    a,b=shape(left),shape(right)
    if any(not isinstance(kind,ArrayType)and any(isinstance(part,ArrayType)for part in alternatives(kind))for kind in (a,b)):
        raise ClassUnsupported(node,'array operators over differing typecode alternatives require a finite per-branch buffer-operation adapter; that operator layout is not implemented',proof='finite native array operator alternatives')
    if not isinstance(a,ArrayType)and not isinstance(b,ArrayType):return None
    if isinstance(operator,ast.Mult):kind=a if isinstance(a,ArrayType)else b
    elif isinstance(operator,ast.Add)and isinstance(a,ArrayType):kind=a
    else:raise ClassUnsupported(node,'native array operator '+type(operator).__name__+' is not implemented; array buffers currently support concatenation and repetition',types=(('left',a),('right',b)),proof='native array operator protocol')
    return model.cell(plan,node,kind,identity=identity)


def emit_binary(emitter,operator,left,right,node,wanted,*,inplace=False):
    from .native_classes import Expression
    from .native_class_builtins import _type_name
    if not isinstance(left.kind,ArrayType)and not isinstance(right.kind,ArrayType):return None
    if isinstance(operator,ast.Add)and isinstance(left.kind,ArrayType):
        kind=left.kind
        if right.kind!=kind:
            if inplace and not isinstance(right.kind,ArrayType):message='format!("TypeError: can only extend array with array (not \\\"{}\\\")",'+_type_name(emitter,right,node)+')'
            # array_inplace_concat extends through array_do_extend, which checks the typecode.
            elif inplace:message='"TypeError: can only extend with array of same kind".to_owned()'
            else:message='"TypeError: bad argument type for built-in operation".to_owned()'
            return error(emitter,node,wanted,message)
        method='extend_raw'if inplace else'concat'
        result=emitter.at('class_array_'+str(ord(kind.code))+'_'+method+'(&'+left.code+',&'+right.code+')',node)
        if inplace:result='{'+result+';'+left.code+'.clone()}'
        return emitter.encoded(result,kind,wanted,node)
    if isinstance(operator,ast.Mult):
        array,count=(left,right)if isinstance(left.kind,ArrayType)else(right,left);kind=array.kind
        if count.kind not in {'int','bool','int_bool'}:
            return error(emitter,node,wanted,'format!("TypeError: can\'t multiply sequence by non-int of type \'{}\'",'+_type_name(emitter,count,node)+')')
        result=emitter.at('class_array_'+str(ord(kind.code))+'_repeat(&'+array.code+',&('+emitter.number(count)+'),'+str(inplace).lower()+')',node)
        return emitter.encoded(result,kind,wanted,node)
    return None


def attribute(model,plan,node,owner):
    from .native_classes import shape,ClassUnsupported
    kind=shape(owner)
    if not array_kind(kind):return None
    if node.attr=='typecode':return model.cell(plan,node,'str')
    if node.attr=='itemsize':return model.cell(plan,node,'int')
    raise ClassUnsupported(node,'array attribute '+repr(node.attr)+' needs its native array attribute or retained bound-method adapter; that API is not implemented',proof='native array attribute '+node.attr)


def emit_attribute(emitter,node,owner,wanted):
    from .native_classes import Expression
    from .native import _string
    from .native_unions import union_kind,project
    if not array_kind(owner.kind):return None
    if union_kind(owner.kind):return Expression(project(owner.kind,owner.code,lambda part,code:emit_attribute(emitter,node,Expression(code,part),wanted).code),wanted)
    if node.attr=='typecode':return Expression('NativeText::from('+_string(owner.kind.code)+')',wanted)
    if node.attr=='itemsize':return Expression('class_from_usize(std::mem::size_of::<'+owner.kind.raw+'>())',wanted)
    return None


class ArrayCursor:
    @staticmethod
    def owned(record):
        from .native_classes import shape
        return (shape(record.source),)
    @staticmethod
    def demand(registry,plan,node,record,environment,active):return record.element
    @staticmethod
    def may_call(registry,record,seen):return False
    @staticmethod
    def fields(emitter,record):
        from .native_classes import shape
        return 'source:Option<'+emitter.rust_type(shape(record.source))+'>,index:usize'
    @staticmethod
    def pull(registry,emitter,node,value,active):
        from .native_classes import Expression,shape
        from .native_unions import project,union_kind
        kind=shape(value.kind.record.source);wanted=shape(value.kind.record.element)
        state,source,item=(emitter.fresh()for _ in range(3))
        reverse=value.kind.record.operation=='array_reverse'
        index=state+'.index-1'if reverse else state+'.index'
        def read(part,code):
            raw=emitter.fresh()
            converted=emitter.coerce(Expression(decode(emitter,part,raw,node),part.element),wanted,node)
            result=emitter.fresh()
            # A match (not a closure) so a failing unicode read can propagate.
            return '{let '+result+'=match ('+code+').0.borrow().get('+index+').copied(){Some('+raw+')=>Some('+converted+'),None=>None};'+result+'}'
        select=project(kind,source,read)if union_kind(kind)else read(kind,source)
        if reverse:select='if '+state+'.index==0{None}else{'+select+'}'
        change=state+'.index'+('-=1;'if reverse else'+=1;')
        code='{let mut '+state+'='+value.code+'.borrow_mut();let '+item+'=match '+state+'.source.clone(){Some('+source+')=>'+select+',None=>None};match '+item+'{Some(value)=>{'+change+'Some(value)},None=>{'+state+'.source=None;None}}}'
        return Expression(code,wanted)



def source_cursor(registry,plan,node,value,identity,operation):
    from .native_classes import shape,Cell
    kind=shape(value)
    if not array_kind(kind):return None
    record=registry._record(plan,node,'array_reverse'if operation=='reverse'else'array_source',identity)
    from .native_iterator_hints import ABSENT,IndexedOwnerHint
    record.hint_protocol=IndexedOwnerHint(reverse=True)if operation=='reverse'else ABSENT
    record.adapter=ArrayCursor
    registry._contribute(record.source,value,node)
    registry._contribute(record.element,registry.model.cell_for_kind(element_kind(kind)),node)
    return record.kind


def construct_cursor(registry,emitter,node,value,kind):
    from .native_classes import Expression
    if not array_kind(value.kind):return None
    if kind is None:
        kind=registry.sites[emitter.plan.index,id(node),'array_source',None].kind
    if getattr(kind.record,'adapter',None)is not ArrayCursor:return None
    kind.record.emitted=True
    setup,owner=emitter.capture(value);index=emitter.fresh()
    if kind.record.operation=='array_reverse':
        from .native_unions import union_kind,project
        start=project(owner.kind,'('+owner.code+').clone()',lambda part,code:'{let len='+code+'.0.borrow().len();len}')if union_kind(owner.kind)else owner.code+'.0.borrow().len()'
    else:start='0_usize'
    setup+='let '+index+'='+start+';'
    from .native_classes import shape
    payload=emitter.coerce(owner,shape(kind.record.source),node)
    return Expression('{'+setup+'Rc::new(RefCell::new(ClassIteratorState_'+str(kind.index)+'{source:Some('+payload+'),index:'+index+'}))}',kind)


@dataclass
class ArrayMethod:
    owner:object
    name:str
    result:object
    error:str|None=None
    source:object=None


COPY_METHODS=frozenset({'__copy__','__deepcopy__'})
METHODS=COPY_METHODS | {'append','extend','frombytes','fromlist','tobytes','tolist','pop','reverse','clear','byteswap','count','index','remove','insert','buffer_info',
                        'tounicode','fromunicode'}
SEARCH_VALUES=frozenset({'int','bool','int_bool','float','str'})


def method_binding(name,count,keywords):
    if name=='extend':
        total=count+len(keywords)
        if total>1:return 'TypeError: extend() takes at most 1 argument ('+str(total)+' given)'
        if count!=1:return 'TypeError: extend() takes exactly 1 positional argument ('+str(count)+' given)'
        return None
    if keywords:return 'TypeError: array.'+name+'() takes no keyword arguments'
    if name in {'append','frombytes','fromlist','count','remove','fromunicode','__deepcopy__'}:
        if count!=1:return 'TypeError: array.'+name+'() takes exactly one argument ('+str(count)+' given)'
    elif name=='index':
        if count<1:return 'TypeError: index expected at least 1 argument, got '+str(count)
        if count>3:return 'TypeError: index expected at most 3 arguments, got '+str(count)
    elif name=='insert':
        if count!=2:return 'TypeError: insert expected 2 arguments, got '+str(count)
    elif name=='pop':
        if count>1:return 'TypeError: pop expected at most 1 argument, got '+str(count)
    elif count:return 'TypeError: array.'+name+'() takes no arguments ('+str(count)+' given)'
    return None


def analyze_method(model,plan,node,owner,arguments,keywords,environment):
    from .native_classes import shape,ClassUnsupported
    kind=shape(owner)
    name=node.func.attr
    if not isinstance(kind,ArrayType):
        if not array_kind(kind):return None
        if name!='extend'and name not in COPY_METHODS:raise ClassUnsupported(node,'array method '+repr(name)+' on differing typecode alternatives needs a finite per-branch method adapter; that call layout is not implemented',proof='finite native array method alternatives')
    if name not in METHODS:raise ClassUnsupported(node,'array method '+repr(name)+' is not implemented by the native numeric-buffer adapter',proof='native array method '+name)
    if any(isinstance(value,ast.Starred)for value in node.args)or any(key is None for key,_ in keywords):
        raise ClassUnsupported(node,'array method '+repr(name)+' with expanded starred/keyword arguments needs a retained typed method-binding adapter; that call form is not implemented',proof='expanded native array method arguments')
    error=method_binding(name,len(arguments),keywords)
    from .native_types import TupleType,alternatives
    result=(EMPTY if error else ListType(kind.element)if name=='tolist'else'bytes'if name=='tobytes'else kind.element if name=='pop'
            else'int'if name in {'count','index'}else TupleType(('int','int'))if name=='buffer_info'else'str'if name=='tounicode'
            else kind if name in COPY_METHODS else'none')
    if not error and name in {'tounicode','fromunicode'}:
        # array_array_fromunicode_impl checks the argument type before the typecode.
        if name=='fromunicode'and shape(arguments[0])!='str':
            if any(choice=='str'for choice in alternatives(shape(arguments[0]))or()):
                raise ClassUnsupported(node,'array.fromunicode() over a str union needs a per-branch type check; that call layout is not implemented',proof='array fromunicode argument union')
            record=ArrayMethod(kind,name,model.cell_for_kind(EMPTY),'fromunicode_type')
            if not hasattr(model,'native_array_methods'):model.native_array_methods={}
            model.native_array_methods[plan.index,id(node)]=record
            return model.remember(plan,node,record.result)
        if kind.code!='w':error='ValueError: '+name+"() may only be called on unicode type arrays ('u' or 'w')";result=EMPTY
    if not error and name in {'count','index','remove'}:
        # Searches compare decoded items with == (array_array_count/index/remove); numeric operands are implemented.
        for value in arguments[:1]:
            if any(choice not in SEARCH_VALUES for choice in alternatives(shape(value))or()):
                raise ClassUnsupported(node,'array.'+name+'() is implemented for int, bool and float operands; other operands need their == protocol',types=(('value',shape(value)),),proof='array search equality protocol')
    if not error and name in {'index','insert'}:
        for value in (arguments[1:]if name=='index'else arguments[:1]):
            if any(choice not in {'int','bool','int_bool'}for choice in alternatives(shape(value))or()):
                raise ClassUnsupported(node,'array.'+name+'() index arguments need their __index__ protocol or TypeError path; builtin integers are implemented',types=(('index',shape(value)),),proof='array index argument conversion')
    record=ArrayMethod(kind,name,model.cell_for_kind(result),error)
    if not error and name in {'extend','fromlist'}:
        value=arguments[0]
        source_kind=shape(value)
        if name=='fromlist'and not isinstance(source_kind,ListType):record.error='TypeError: arg must be list';record.result=model.cell_for_kind(EMPTY)
        elif name=='extend'and array_kind(source_kind):
            if set(alternatives(kind)).isdisjoint(alternatives(source_kind)):
                record.error='TypeError: can only extend with array of same kind'
                record.result=model.cell_for_kind(EMPTY)
        else:
            record.source=model.iterators.source(plan,node,value,('array_method',name),environment=environment)
            model.iterators.demand(plan,node,model.cell_for_kind(record.source),environment)
    if not hasattr(model,'native_array_methods'):
        model.native_array_methods={}
        from .native_callback_effects import register
        register(model,lambda caller,call:any(key==(caller.index,id(call))and site.source is not None for key,site in model.native_array_methods.items()))
    model.native_array_methods[plan.index,id(node)]=record
    if name=='tolist'and not error:
        # A fresh list allocation owned by this call site (slices and other list operations need its origin).
        record.result=model.cell(plan,node,'list',(model.cell_for_kind(kind.element),))
        return record.result
    return model.remember(plan,node,record.result)


def emit_extend(emitter,node,owner,source,iterator):
    from .native_classes import Expression
    from .native_unions import project

    def destination(kind,code):
        receiver=Expression(code,kind)
        if not array_kind(source.kind):
            return build_iterable(emitter,node,kind,source,iterator,append_to=receiver).code

        def array_argument(source_kind,source_code):
            if source_kind!=kind:
                return error(emitter,node,'none','"TypeError: can only extend with array of same kind".to_owned()').code
            return emitter.at('class_array_'+str(ord(kind.code))+'_extend_raw(&'+code+',&'+source_code+')',node)

        return project(source.kind,source.code,array_argument)

    return Expression(project(owner.kind,owner.code,destination),'none')


def emit_method(emitter,node):
    from .call_semantics import normalize_call
    from .native_classes import Expression
    from .native_class_builtins import _type_name
    from .native import _string
    record=getattr(emitter.model,'native_array_methods',{}).get((emitter.plan.index,id(node)))
    if record is None:return None
    setup,owner=emitter.capture(emitter.expression(node.func.value));arguments=[]
    for argument in normalize_call(node).evaluation_order:
        before,value=emitter.capture(emitter.expression(argument.expression));setup+=before;arguments.append(value)
    wanted=emitter.kind(node);kind=record.owner;name=record.name
    if record.error=='fromunicode_type':
        result=error(emitter,node,wanted,'format!("TypeError: fromunicode() argument must be str, not {}",'+_type_name(emitter,arguments[0],node)+')')
    elif record.error:result=error(emitter,node,wanted,_string(record.error)+'.to_owned()')
    elif name in COPY_METHODS:result=emit_copy(emitter,node,owner)
    elif name=='tounicode':result=Expression(emitter.at('class_array_119_unicode(&'+owner.code+')',node),'str')
    elif name=='fromunicode':result=Expression(emitter.at('class_array_119_extend_text(&'+owner.code+',&'+arguments[0].code+')',node),'none')
    elif name=='extend':result=emit_extend(emitter,node,owner,arguments[0],record.source)
    elif name=='fromlist':
        result=build_iterable(emitter,node,kind,arguments[0],record.source,append_to=owner,atomic=True)
    elif name=='append':
        raw=emitter.fresh();code='let '+raw+'='+pack(emitter,node,kind,arguments[0])+';'+emitter.at('class_array_'+str(ord(kind.code))+'_append_raw(&'+owner.code+','+raw+')',node)+';'
        result=Expression('{'+code+'}', 'none')
    elif name=='frombytes':
        # array_array_frombytes_impl: any buffer with itemsize 1; the receiver's own
        # buffer is exported during the resize (BufferError when it grows).
        from .native_unions import project,union_kind
        extend='class_array_'+str(ord(kind.code))+'_extend_bytes(&'+owner.code+','
        def source(choice,code):
            if choice=='bytes':return emitter.at(extend+'&('+code+'))',node)
            if getattr(choice,'_native_bytearray',False):
                held=emitter.fresh()
                return '{let '+held+'=('+code+').0.borrow().clone();'+emitter.at(extend+'&'+held+')',node)+'}'
            if getattr(choice,'_native_array',False):
                if choice.code not in 'bB':return emitter.at('Err::<(),String>("TypeError: a bytes-like object is required".to_owned())',node)
                held=emitter.fresh()
                alias=('if Rc::ptr_eq(&('+code+').0,&'+owner.code+'.0)&&!'+held+'.is_empty(){'+emitter.at('Err::<(),String>("BufferError: cannot resize an array that is exporting buffers".to_owned())',node)+'}else{'
                       if choice==kind else'')
                return ('{let '+held+':Vec<u8>=('+code+').0.borrow().iter().flat_map(|item|item.to_ne_bytes()).collect();'+alias
                        +emitter.at(extend+'&'+held+')',node)+('}'if alias else'')+'}')
            return error(emitter,node,'none','format!("TypeError: a bytes-like object is required, not \'{}\'",'+_type_name(emitter,Expression(code,choice),node)+')').code
        value=arguments[0]
        code=project(value.kind,value.code,source)if union_kind(value.kind)else source(value.kind,value.code)
        result=Expression('{'+code+';}','none')
    elif name=='tobytes':result=Expression(emitter.at('class_array_'+str(ord(kind.code))+'_asbytes(&'+owner.code+')',node),'bytes')
    elif name=='tolist':
        raw,items=emitter.fresh(),emitter.fresh()
        code=('{let mut '+items+'=Vec::new();for '+raw+' in '+owner.code+'.0.borrow().iter().copied(){'+items+'.push('+decode(emitter,kind,raw,node)+');}'+items+'}')
        result=Expression('class_list('+code+')',ListType(kind.element))
    elif name in {'count','index','remove'}:
        from .native_unions import project,union_kind
        data,raw,position,found,label=(emitter.fresh()for _ in range(5))
        target=arguments[0]
        def equal(choice,code):
            return emitter.comparison(ast.Eq(),Expression(decode(emitter,kind,raw,node),kind.element),Expression('('+code+').clone()',choice),node)
        test=project(target.kind,target.code,equal)if union_kind(target.kind)else equal(target.kind,target.code)
        if name=='count':
            code=('{let '+data+'='+owner.code+'.0.borrow();let mut '+found+'=0_usize;for '+raw+' in '+data+'.iter().copied(){if '+test+'{'+found+'+=1;}}class_from_usize('+found+')}')
            result=Expression(code,'int')
        else:
            start,stop='0_usize','usize::MAX'
            bounds=''
            if name=='index'and len(arguments)>1:
                # array_array_index_impl: slice-style clamped bounds, negative values counted from the end.
                for bound,value in zip(('native_index_start','native_index_stop'),arguments[1:]):
                    number=emitter.number(value)
                    if emitter.model.integer=='bigint':
                        wide='{let held='+number+';held.to_i128().unwrap_or(if held.is_negative(){i128::MIN}else{i128::MAX})}'
                    else:wide='(('+number+') as i128)'
                    bounds+='let '+bound+':i128=('+wide+').clamp(isize::MIN as i128,isize::MAX as i128);'
                length=owner.code+'.0.borrow().len() as i128'
                bounds+='let native_index_start=if native_index_start<0{(native_index_start+'+length+').max(0)}else{native_index_start};'
                start='(native_index_start as usize)'
                if len(arguments)>2:
                    bounds+='let native_index_stop=if native_index_stop<0{native_index_stop+'+length+'}else{native_index_stop};'
                    stop='(native_index_stop.max(0) as usize)'
            missing=emitter.at('Err::<usize,String>("ValueError: array.'+name+'(x): x not in array".to_owned())',node)
            search=("{"+bounds+"let "+data+"="+owner.code+".0.borrow();'"+label+":{let mut "+position+"="+start+";while "+position+"<"+stop+"&&"+position+"<"+data+".len(){let "+raw+"="+data+"["+position+"];if "
                    +test+"{break '"+label+" Some("+position+");}"+position+"+=1;}None}}")
            located='match '+search+'{Some(value)=>value,None=>'+missing+'}'
            if name=='index':result=Expression('class_from_usize('+located+')','int')
            else:result=Expression('{let '+position+'='+located+';'+owner.code+'.0.borrow_mut().remove('+position+');}','none')
    elif name=='insert':
        index,value=arguments
        number=emitter.number(index)
        wide='('+number+').to_i128()'if emitter.model.integer=='bigint'else'Some(('+number+') as i128)'
        where,packed,data=emitter.fresh(),emitter.fresh(),emitter.fresh()
        converted=emitter.at('('+wide+').filter(|value|isize::try_from(*value).is_ok()).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())',node)
        code=('let '+where+'='+converted+';let '+packed+'='+pack(emitter,node,kind,value)+';{let mut '+data+'='+owner.code+'.0.borrow_mut();let length='+data+'.len() as i128;'
              'let '+where+'=if '+where+'<0{('+where+'+length).max(0)}else{'+where+'.min(length)};'
              +emitter.at(data+'.try_reserve(1).map_err(|_|"MemoryError".to_owned())',node)+';'+data+'.insert('+where+' as usize,'+packed+');}')
        result=Expression('{'+code+'}','none')
    elif name=='buffer_info':
        data=emitter.fresh()
        address='Int::from_i128(address as i128)'if emitter.model.integer=='bigint'else'(address as NativeInt)'
        length='Int::from_i128('+data+'.len() as i128)'if emitter.model.integer=='bigint'else'('+data+'.len() as NativeInt)'
        code=('{let '+data+'='+owner.code+'.0.borrow();let address=if '+data+'.is_empty(){0_usize}else{'+data+'.as_ptr() as usize};('+address+','+length+')}')
        from .native_types import TupleType
        result=Expression(code,TupleType(('int','int')))
    elif name in {'clear','reverse','byteswap'}:
        if name=='byteswap':code='class_array_'+str(ord(kind.code))+'_swap(&'+owner.code+');'
        else:code=owner.code+'.0.borrow_mut().'+name+'();'
        result=Expression('{'+code+'}', 'none')
    else:
        from .native_index_conversion import ssize_index
        index=ssize_index(emitter,node,arguments[0])if arguments else'-1_isize'
        code=emitter.at('class_array_'+str(ord(kind.code))+'_pop(&'+owner.code+','+index+')',node)
        result=Expression(decode(emitter,kind,code,node),kind.element)
    before,result=emitter.capture(result)
    return Expression('{'+setup+before+emitter.coerce(result,wanted,node)+'}',wanted)


def comparison(emitter,operator,left,right,node):
    """array_richcompare: items compared as Python numbers up to the first difference, then sizes."""
    from .native_classes import Expression
    from .native_class_builtins import _error
    symbols={ast.Eq:'==',ast.NotEq:'!=',ast.Lt:'<',ast.LtE:'<=',ast.Gt:'>',ast.GtE:'>='}
    if type(operator)not in symbols:return None
    arrays=[isinstance(value.kind,ArrayType)for value in(left,right)]
    if not any(arrays):return None
    if not all(arrays):
        if any(getattr(value.kind,'_native_bytearray',False)or getattr(value.kind,'_native_array',False)and not isinstance(value.kind,ArrayType)for value in(left,right)):return None
        # array returns NotImplemented to other operands: == and != fall back to identity.
        if isinstance(operator,(ast.Eq,ast.NotEq)):return str(isinstance(operator,ast.NotEq)).lower()
        from .native_class_builtins import _type_name
        names=[('"array.array"'if isinstance(value.kind,ArrayType)else _type_name(emitter,value,node))for value in(left,right)]
        message='format!("TypeError: \'%s\' not supported between instances of \'{}\' and \'{}\'",%s,%s)'%(symbols[type(operator)],names[0],names[1])
        return _error(emitter,node,'bool',message).code
    a,b,x,y,k,la,lb=(emitter.fresh()for _ in range(7))
    first=Expression(decode(emitter,left.kind,x+'['+k+']',node),left.kind.element)
    second=Expression(decode(emitter,right.kind,y+'['+k+']',node),right.kind.element)
    equal=emitter.comparison(ast.Eq(),first,second,node)
    if isinstance(operator,(ast.Eq,ast.NotEq)):differ=str(isinstance(operator,ast.NotEq)).lower()
    else:differ=emitter.comparison(type(operator)(),first,second,node)
    code=('{let '+a+'=('+left.code+').clone();let '+b+'=('+right.code+').clone();let '+x+'='+a+'.0.borrow();let '+y+'='+b+'.0.borrow();'
          'let ('+la+','+lb+')=('+x+'.len(),'+y+'.len());')
    sizes='('+la+symbols[type(operator)]+lb+')'
    if isinstance(operator,(ast.Eq,ast.NotEq)):
        code+='if '+la+'!='+lb+'{'+str(isinstance(operator,ast.NotEq)).lower()+'}else{'
    else:code+='{'
    code+=('let mut '+k+'=0_usize;while '+k+'<'+la+'&&'+k+'<'+lb+'{if !('+equal+'){break;}'+k+'+=1;}'
           'if '+k+'>='+la+'||'+k+'>='+lb+'{'+sizes+'}else{'+differ+'}}}')
    return code
