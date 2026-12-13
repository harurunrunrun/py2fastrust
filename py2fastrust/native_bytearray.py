"""Canonical mutable bytes over an owned, aliased native u8 buffer."""
import ast
from dataclasses import dataclass

@dataclass(frozen=True)
class ByteArrayType:
 _native_kind_tag='bytearray'
 _native_bytearray=True
 _native_stored_reference=True
 _native_reference_cloneable=True
 _native_owned_kinds=()
 _native_python_type_name='bytearray'
 rust='ClassByteArray'
 element='int'

BYTEARRAY=ByteArrayType()

def retain(model):
 model.native_bytearray_required=True
 model.native_bytes_constructor_required=True
 model.native_frame_slices_required=True
 return BYTEARRAY

def requires_frames(analysis):
 from .references import BuiltinIdentity
 return any({BuiltinIdentity('bytearray'),BuiltinIdentity('memoryview')}.intersection(call.identity.alternatives)
            for facts in analysis.scopes.values()for call in facts.calls.values())

@dataclass
class Construction:
 source:object=None
 error:str|None=None
 codec:str|None=None


def _text_codec(model,node,arguments,keywords):
 """bytearray(str, encoding[, errors]) is str.encode(encoding, errors) for a proved codec."""
 from .native_classes import shape
 from .native_text_encoding import utf8_name,ascii_name
 if any(isinstance(argument,ast.Starred)for argument in node.args)or any(key.arg is None for key in node.keywords):return None
 bound=dict(zip(('source','encoding','errors'),node.args));bound.update((key.arg,key.value)for key in node.keywords)
 values=dict(zip(('source','encoding','errors'),arguments));values.update(keywords)
 if set(bound)-{'source','encoding','errors'}or len(node.args)>3 or 'source'not in values or shape(values['source'])!='str':return None
 encoding,errors=bound.get('encoding'),bound.get('errors')
 if not(isinstance(encoding,ast.Constant)and isinstance(encoding.value,str)and '\0'not in encoding.value):return None
 if errors is not None and not(isinstance(errors,ast.Constant)and errors.value=='strict'):return None
 if utf8_name(encoding.value):return 'utf8'
 if ascii_name(encoding.value):return 'ascii'
 return None


def analyze_constructor(model,plan,node,arguments,keywords,environment,factory):
 from .native_classes import ClassUnsupported,shape
 if len(arguments)>1 or any(name in {'encoding','errors'}for name,_ in keywords):
  codec=_text_codec(model,node,arguments,keywords)
  if codec is None:
   raise ClassUnsupported(node,'bytearray text encoding/errors construction is implemented for a str source with a literal UTF-8 or ASCII encoding name and strict errors; other forms need the codec registry',proof='native bytearray encoding constructor')
  record=Construction(codec=codec)
  if not hasattr(model,'native_bytearray_constructors'):model.native_bytearray_constructors={}
  model.native_bytearray_constructors[plan.index,id(node)]=record
  if codec=='ascii':model.ascii_encode_required=True
  return factory(retain(model))
 record=Construction()
 if len(arguments)+sum(name=='source'for name,_ in keywords)>1:record.error="TypeError: argument for bytearray() given by name ('source') and position (1)"
 for name,_ in keywords:
  if name!='source':record.error="TypeError: bytearray() got an unexpected keyword argument '"+str(name)+"'"
 values=arguments+[value for name,value in (keywords.items()if isinstance(keywords,dict)else keywords)if name=='source']
 if not record.error and values:
  from .native_index_protocol import guard_unimplemented_source_index
  guard_unimplemented_source_index(model,node,values[0],'bytearray()')
  kind=shape(values[0])
  if kind is None and not model.final:
   from .native_guard_flow import AnalysisPending
   raise AnalysisPending()
  if getattr(kind,'_native_array',False):
   raise ClassUnsupported(node,'bytearray construction from a numeric array requires its raw buffer export rather than integer iteration; that buffer-protocol constructor is not implemented',proof='bytearray raw numeric buffer initialization')
  from .native_types import alternatives
  if len(alternatives(kind))>1:
   raise ClassUnsupported(node,'bytearray constructor source alternatives need per-type count/buffer/iterable dispatch; that finite constructor-source adapter is not implemented',types=(('source',kind),),proof='finite bytearray constructor source alternatives')
  if kind not in {'int','bool','int_bool','bytes','str','float','none',BYTEARRAY}:
   record.source=model.iterators.source(plan,node,values[0],('bytearray_constructor',),environment=environment)
   model.iterators.demand(plan,node,model.cell_for_kind(record.source),environment)
 if not hasattr(model,'native_bytearray_constructors'):
  model.native_bytearray_constructors={}
  from .native_callback_effects import register
  register(model,lambda caller,call:(caller.index,id(call))in model.native_bytearray_constructors and model.native_bytearray_constructors[caller.index,id(call)].source is not None)
 model.native_bytearray_constructors[plan.index,id(node)]=record
 return factory(retain(model))


def failure(emitter,node,kind,message):
 from .native_classes import Expression
 return Expression(emitter.at('Err::<'+emitter.rust_type(kind)+',String>('+message+')',node),kind)


def pack(emitter,node,value):
 from .native_classes import ClassUnsupported,Expression
 from .native_unions import union_kind,project
 from .native_class_builtins import _type_name
 if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:pack(emitter,node,Expression(code,kind)))
 if value.kind in {'int','bool','int_bool'}:return emitter.at('class_bytearray_pack(&('+emitter.number(value)+'))',node)
 if getattr(value.kind,'name',None)is not None:
  raise ClassUnsupported(node,"bytearray element needs this source object's __index__ conversion; custom byte numeric conversion is not implemented",types=(('element',value.kind),),proof='bytearray element __index__ protocol')
 return emitter.at('Err::<u8,String>(format!("TypeError: \'{}\' object cannot be interpreted as an integer",'+_type_name(emitter,value,node)+'))',node)


def materialize(emitter,node,value,cursor_kind):
 from .native_classes import Expression
 values=emitter.fresh()
 if value.kind in {'bytes',BYTEARRAY}:
  code='('+value.code+').clone()'if value.kind=='bytes'else'('+value.code+').0.borrow().clone()'
  return 'let '+values+'='+code+';',values
 cursor=emitter.model.iterators.construct(emitter,node,value,kind=cursor_kind)
 setup,cursor=emitter.capture(cursor)
 pulled=emitter.model.iterators.pull(emitter,node,cursor);item=emitter.fresh();raw=emitter.fresh()
 setup+='let mut '+values+'=Vec::<u8>::new();loop{let Some('+item+')=('+pulled.code+')else{break;};let '+raw+'='+pack(emitter,node,Expression(item,pulled.kind))+';'
 setup+=emitter.at(values+'.try_reserve(1).map_err(|_|"MemoryError".to_owned())',node)+';'+values+'.push('+raw+');}'
 return setup,values


def emit_constructor(emitter,node,arguments,keywords):
 from .native_classes import Expression
 from .native import _string
 from .native_class_builtins import _type_name
 record=emitter.model.native_bytearray_constructors[emitter.plan.index,id(node)]
 if record.error:return failure(emitter,node,BYTEARRAY,_string(record.error)+'.to_owned()')
 if record.codec is not None:
  text=(arguments+[value for name,value in (keywords.items()if isinstance(keywords,dict)else keywords)if name=='source'])[0]
  held=emitter.fresh()
  data=(emitter.at('class_ascii_encode(std::str::from_utf8(('+held+').as_bytes()).unwrap())',node)if record.codec=='ascii'
        else '('+held+').as_bytes().to_vec()')
  return Expression('{let '+held+'=('+text.code+').clone();class_bytearray_new('+data+')}',BYTEARRAY)
 values=arguments+[value for name,value in (keywords.items()if isinstance(keywords,dict)else keywords)if name=='source']
 if not values:return Expression('class_bytearray_new(Vec::new())',BYTEARRAY)
 value=values[0]
 if value.kind in {'int','bool','int_bool'}:code=emitter.at('class_bytes_count(&('+emitter.number(value)+'))',node)
 elif value.kind in {'bytes',BYTEARRAY}:code='('+value.code+').clone()'if value.kind=='bytes'else'('+value.code+').0.borrow().clone()'
 elif value.kind in {'str','float','none'}:
  message='"TypeError: string argument without an encoding".to_owned()'if value.kind=='str'else'format!("TypeError: cannot convert \'{}\' object to bytearray",'+_type_name(emitter,value,node)+')'
  return failure(emitter,node,BYTEARRAY,message)
 else:
  setup,name=materialize(emitter,node,value,record.source)
  return Expression('{'+setup+'class_bytearray_new('+name+')}',BYTEARRAY)
 data=emitter.fresh()
 return Expression('{let '+data+'='+code+';class_bytearray_new('+data+')}',BYTEARRAY)


def analyze_binary(model,plan,node,operator,left,right,identity=None):
 from .native_classes import shape,ClassUnsupported
 a,b=shape(left),shape(right)
 if BYTEARRAY not in {a,b}:return None
 if isinstance(operator,ast.Add)and a not in {BYTEARRAY,'bytes'}:
  if a is None and not model.final:
   from .native_guard_flow import AnalysisPending
   raise AnalysisPending()
  raise ClassUnsupported(node,'concatenation with bytearray on the right needs the original left operand protocol and type-specific error adapter; that reflected concatenation form is not implemented',proof='left operand bytearray concatenation protocol')
 if isinstance(operator,(ast.Add,ast.Mult)):
  result='bytes'if isinstance(operator,ast.Add)and a=='bytes'else BYTEARRAY
  return model.cell(plan,node,result,identity=identity)
 raise ClassUnsupported(node,'bytearray operator '+type(operator).__name__+' is not implemented; native mutable bytes support concatenation and repetition',proof='native bytearray operator')


def emit_binary(emitter,operator,left,right,node,wanted,inplace=False):
 from .native_classes import Expression,ClassUnsupported
 from .native_class_builtins import _type_name
 if BYTEARRAY not in {left.kind,right.kind}:return None
 if isinstance(operator,ast.Mult):
  owner,count=(left,right)if left.kind==BYTEARRAY else(right,left)
  if count.kind not in {'int','bool','int_bool'}:return failure(emitter,node,wanted,'format!("TypeError: can\'t multiply sequence by non-int of type \'{}\'",'+_type_name(emitter,count,node)+')')
  return Expression(emitter.at('class_bytearray_repeat(&'+owner.code+',&('+emitter.number(count)+'),'+str(inplace).lower()+')',node),wanted)
 if isinstance(operator,ast.Add):
  from .native_unions import union_kind,project
  from .native_types import alternatives
  if left.kind==BYTEARRAY and union_kind(right.kind)and all(kind in {BYTEARRAY,'bytes'}or getattr(kind,'_native_array',False)for kind in alternatives(right.kind)):
   # bytearray_concat accepts any buffer: dispatch each runtime alternative.
   return Expression(project(right.kind,right.code,lambda kind,code:emit_binary(emitter,operator,left,Expression('('+code+').clone()',kind),node,wanted,inplace).code),wanted)
  if left.kind==BYTEARRAY and getattr(right.kind,'_native_array',False):
   source='('+right.code+').0.borrow().as_slice()'
   function='class_bytearray_concat'
   arguments='&'+left.code+','+source+','+str(inplace).lower()
   if right.kind.raw!='u8':
    emitter.model.native_bytearray_concat_array_required=True
    function='class_bytearray_concat_array'
    arguments+=',|item|item.to_ne_bytes()'
   result=emitter.fresh()
   return Expression('{let '+result+'='+emitter.at(function+'('+arguments+')',node)+';'+result+'}',wanted)
  if left.kind not in {BYTEARRAY,'bytes'}or right.kind not in {BYTEARRAY,'bytes'}:
   return failure(emitter,node,wanted,'format!("TypeError: can\'t concat {} to bytearray",'+_type_name(emitter,right,node)+')')
  source='('+right.code+').clone()'if right.kind=='bytes'else'('+right.code+').0.borrow().clone()'
  if left.kind=='bytes':return Expression('{let mut result='+left.code+'.clone();let other='+source+';'+emitter.at('result.try_reserve(other.len()).map_err(|_|"MemoryError".to_owned())',node)+';result.extend_from_slice(&other);result}',wanted)
  raw=emitter.fresh();setup=''
  if inplace and right.kind==BYTEARRAY:
   setup+='if Rc::ptr_eq(&'+left.code+'.0,&'+right.code+'.0)&&!'+right.code+'.0.borrow().is_empty(){'+emitter.at('Err::<(),String>("BufferError: Existing exports of data: object cannot be re-sized".to_owned())',node)+';}'
  setup+='let '+raw+'='+source+';'
  return Expression('{'+setup+emitter.at('class_bytearray_concat(&'+left.code+',&'+raw+','+str(inplace).lower()+')',node)+'}',wanted)
 raise ClassUnsupported(node,'this bytearray binary operator has no native lowering',proof='native bytearray binary operator')


def indexed(model,plan,node,owner,index,environment,value=None):
 from .native_classes import shape
 if shape(owner)!=BYTEARRAY:return None
 if not hasattr(model,'native_bytearray_indices'):model.native_bytearray_indices={}
 model.native_bytearray_indices[plan.index,id(node)]=(model.flow_copy(owner),model.flow_copy(index))
 return model.remember(plan,node,model.cell(plan,node,'int')if value is None else value)


def captured_store(model,plan,node,value,environment):
 record=getattr(model,'native_bytearray_indices',{}).get((plan.index,id(node)))
 if record is not None:
  indexed(model,plan,node,*record,environment,value)
  return True
 from .native_list_slice_assignment import captured_read
 site=captured_read(model,plan,node)
 return site is not None and analyze_slice_store(model,plan,node,site.owner,value,environment,bounds=site.bounds)


def key(emitter,node,value):
 from .native_class_builtins import _type_name
 from .native_classes import ClassUnsupported
 if value.kind in {'int','bool','int_bool'}:return emitter.at('class_bytearray_key(&('+emitter.number(value)+'))',node)
 if getattr(value.kind,'name',None)is not None:raise ClassUnsupported(node,'bytearray index requires the source object __index__ protocol; custom integral indexes are not implemented',proof='bytearray index __index__ protocol')
 return emitter.at('Err::<isize,String>(format!("TypeError: bytearray indices must be integers or slices, not {}",'+_type_name(emitter,value,node)+'))',node)


def emit_index(emitter,node,owner,index,wanted=None,value=None):
 from .native_classes import Expression
 if owner.kind!=BYTEARRAY:return None
 position=emitter.fresh();setup='let '+position+'='+key(emitter,node,index)+';'
 if value is not None:
  raw=emitter.fresh();setup+='let '+raw+'='+pack(emitter,node,value)+';'+emitter.at('class_bytearray_set(&'+owner.code+','+position+','+raw+')',node)+';'
  return Expression('{'+setup+'}', 'none')
 raw=emitter.at('class_bytearray_get(&'+owner.code+','+position+')',node)
 decoded='Int::from_i128(('+raw+')as i128)'if emitter.model.integer=='bigint'else'('+raw+')as NativeInt'
 return Expression('{'+setup+decoded+'}',wanted or'int')


@dataclass
class SliceWrite:
 bounds:tuple
 source:object
 cursor:object=None


def analyze_slice_store(model,plan,node,owner,value,environment,*,bounds=None):
 from .native_classes import shape,ClassUnsupported
 if shape(owner)!=BYTEARRAY or not isinstance(node.slice,ast.Slice):return False
 if bounds is None:
  bounds=tuple(None if child is None else model.expression(plan,child,environment)for child in(node.slice.lower,node.slice.upper,node.slice.step))
 from .native_frame_slices import INTEGRAL,INVALID_BOUNDS
 from .native_classes import domain
 from .native_types import alternatives
 for bound in bounds:
  if bound is None:continue
  for kind in alternatives(shape(bound)):
   if kind is None and not model.final:continue
   if domain(kind)not in INTEGRAL|{'none'}|INVALID_BOUNDS:
    raise ClassUnsupported(node.slice,'bytearray slice bound needs its source __index__ method; custom slice-index conversion is not implemented',types=(('bound',kind),),proof='bytearray slice __index__ protocol')
 kind=shape(value)
 if getattr(kind,'_native_array',False):
  raise ClassUnsupported(node,'bytearray slice assignment from a numeric array requires its raw buffer bytes, not integer iteration; that buffer-protocol assignment is not implemented',proof='bytearray raw numeric buffer slice source')
 cursor=None
 if kind not in {BYTEARRAY,'bytes','int','bool','int_bool','float','none','str'}:
  cursor=model.iterators.source(plan,node,value,('bytearray_slice',),environment=environment)
  model.iterators.demand(plan,node,model.cell_for_kind(cursor),environment)
 if not hasattr(model,'native_bytearray_slices'):model.native_bytearray_slices={}
 model.native_bytearray_slices[plan.index,id(node)]=SliceWrite(bounds,model.flow_copy(value),cursor)
 model.native_frame_slices_required=True
 model.remember(plan,node,model.cell(plan,node,BYTEARRAY))
 return True


def reference(emitter,node):
 if not isinstance(node,ast.Subscript):return None
 if(emitter.plan.index,id(node))not in getattr(emitter.model,'native_bytearray_slices',{}):return None
 setup,owner=emitter.capture(emitter.expression(node.value));bounds=[]
 for child in(node.slice.lower,node.slice.upper,node.slice.step):
  if child is None:bounds.append(None)
  else:
   before,bound=emitter.capture(emitter.expression(child));setup+=before;bounds.append(bound)
 return setup,('bytearray_slice',owner,tuple(bounds))


def store_slice(emitter,reference,value,node):
 from .native_frame_slices import convert_bounds
 from .native_classes import ClassUnsupported
 setup,names=convert_bounds(emitter,node,reference[2])
 record=emitter.model.native_bytearray_slices[emitter.plan.index,id(node)]
 if value.kind in {'int','bool','int_bool','float','none','str'}:
  setup+='let _:(Option<i128>,Option<i128>,Option<i128>)=('+','.join(names)+');'
  return setup+failure(emitter,node,'none','"TypeError: can assign only bytes, buffers, or iterables of ints in range(0, 256)".to_owned()').code+';'
 before,values=materialize(emitter,node,value,record.cursor);setup+=before
 return setup+emitter.at('class_bytearray_slice_assign(&'+reference[1].code+','+','.join(names)+','+values+')',node)+';'


class BytearrayCursor:
 @staticmethod
 def owned(record):
  from .native_classes import shape
  return(shape(record.source),)
 @staticmethod
 def demand(registry,plan,node,record,environment,active):return record.element
 @staticmethod
 def may_call(registry,record,seen):return False
 @staticmethod
 def fields(emitter,record):return 'source:Option<ClassByteArray>,index:usize'
 @staticmethod
 def pull(registry,emitter,node,value,active):
  from .native_classes import Expression
  state,source,item=(emitter.fresh()for _ in range(3));reverse=value.kind.record.operation=='bytearray_reverse';index=state+'.index-1'if reverse else state+'.index'
  raw=emitter.fresh();decoded='Int::from_i128('+raw+' as i128)'if emitter.model.integer=='bigint'else raw+' as NativeInt'
  read='{let result='+source+'.0.borrow().get('+index+').copied().map(|'+raw+'|'+decoded+');result}'
  if reverse:read='if '+state+'.index==0{None}else{'+read+'}'
  change=state+'.index'+('-=1;'if reverse else'+=1;')
  return Expression('{let mut '+state+'='+value.code+'.borrow_mut();let '+item+'=match '+state+'.source.clone(){Some('+source+')=>'+read+',None=>None};match '+item+'{Some(value)=>{'+change+'Some(value)},None=>{'+state+'.source=None;None}}}','int')


def source_cursor(registry,plan,node,value,identity,operation):
 from .native_classes import shape
 if shape(value)!=BYTEARRAY:return None
 record=registry._record(plan,node,'bytearray_reverse'if operation=='reverse'else'bytearray_source',identity);record.adapter=BytearrayCursor
 from .native_iterator_hints import IndexedOwnerHint
 record.hint_protocol=IndexedOwnerHint(reverse=operation=='reverse')
 registry._contribute(record.source,value,node);registry._contribute(record.element,registry.model.cell_for_kind('int'),node)
 return record.kind


def construct_cursor(registry,emitter,node,value,kind):
 from .native_classes import Expression
 if value.kind!=BYTEARRAY:return None
 kind=kind or registry.sites[emitter.plan.index,id(node),'bytearray_source',None].kind
 if getattr(kind.record,'adapter',None)is not BytearrayCursor:return None
 kind.record.emitted=True
 setup,owner=emitter.capture(value);index=emitter.fresh();start=owner.code+'.0.borrow().len()'if kind.record.operation=='bytearray_reverse'else'0_usize'
 setup+='let '+index+'='+start+';'
 return Expression('{'+setup+'Rc::new(RefCell::new(ClassIteratorState_'+str(kind.index)+'{source:Some('+owner.code+'),index:'+index+'}))}',kind)


def comparison(emitter,operator,left,right,node):
 from .native_classes import ClassUnsupported
 if BYTEARRAY not in {left.kind,right.kind}:return None
 if isinstance(operator,(ast.In,ast.NotIn))and right.kind in {BYTEARRAY,'bytes'}:
  from .native_class_text_search import emit_membership
  found=emit_membership(emitter,node,left,right)
  return '!('+found+')'if isinstance(operator,ast.NotIn)else found
 if isinstance(operator,(ast.Is,ast.IsNot)):
  code='Rc::ptr_eq(&'+left.code+'.0,&'+right.code+'.0)'if left.kind==right.kind==BYTEARRAY else'false'
  return '!('+code+')'if isinstance(operator,ast.IsNot)else code
 if isinstance(operator,(ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE)):
  if left.kind in {BYTEARRAY,'bytes'}and right.kind in {BYTEARRAY,'bytes'}:
   a=left.code+'.0.borrow().as_slice()'if left.kind==BYTEARRAY else left.code+'.as_slice()';b=right.code+'.0.borrow().as_slice()'if right.kind==BYTEARRAY else right.code+'.as_slice()'
   symbol={ast.Eq:'==',ast.NotEq:'!=',ast.Lt:'<',ast.LtE:'<=',ast.Gt:'>',ast.GtE:'>='}[type(operator)]
   return '('+a+')'+symbol+'('+b+')'
  # bytearray_richcompare compares the raw buffers of any buffer exporter; array
  # returns NotImplemented to a non-array operand, so both orders compare buffers.
  if any(getattr(kind,'_native_array',False)for kind in(left.kind,right.kind))and all(kind==BYTEARRAY or getattr(kind,'_native_array',False)for kind in(left.kind,right.kind)):
   def raw(value):
    if value.kind==BYTEARRAY:return value.code+'.0.borrow().as_slice().to_vec()'
    return value.code+'.0.borrow().iter().flat_map(|item|item.to_ne_bytes()).collect::<Vec<u8>>()'
   symbol={ast.Eq:'==',ast.NotEq:'!=',ast.Lt:'<',ast.LtE:'<=',ast.Gt:'>',ast.GtE:'>='}[type(operator)]
   return '('+raw(left)+')'+symbol+'('+raw(right)+')'
  if isinstance(operator,(ast.Eq,ast.NotEq)):return str(isinstance(operator,ast.NotEq)).lower()
 raise ClassUnsupported(node,'bytearray comparison '+type(operator).__name__+' needs a bytes-like or integral containment adapter; that comparison is not implemented',proof='native bytearray comparison')


@dataclass
class Method:
 name:str
 result:object
 error:str|None=None
 source:object=None
 extend_error:bool=False


def analyze_method(model,plan,node,owner,arguments,keywords,environment):
 from .native_classes import shape,ClassUnsupported
 if shape(owner)!=BYTEARRAY:return None
 name=node.func.attr
 from .native_class_text_search import supports
 from .native_text_transforms import BYTES_NAMES
 if name in {'decode','replace'}|BYTES_NAMES or supports(BYTEARRAY,name):return None
 if name not in {'append','extend','clear','copy','reverse','pop','insert','remove','resize'}:
  raise ClassUnsupported(node,'bytearray method '+repr(name)+' is not implemented; native methods currently implement append, extend, clear, copy, reverse, pop, insert, remove, resize, replace, count, find, rfind, index, rindex, startswith, endswith, decode, ljust, rjust, center, zfill, removeprefix and removesuffix',proof='native bytearray method '+name)
 error=None
 if keywords:error='TypeError: bytearray.'+name+'() takes no keyword arguments'
 elif name=='pop':
  if len(arguments)>1:error='TypeError: pop expected at most 1 argument, got '+str(len(arguments))
 elif name=='insert':
  if len(arguments)!=2:error='TypeError: insert expected 2 arguments, got '+str(len(arguments))
 else:
  expected=1 if name in {'append','extend','remove','resize'}else 0
  if len(arguments)!=expected:error='TypeError: bytearray.'+name+'() takes '+('exactly one argument'if expected else'no arguments')+' ('+str(len(arguments))+' given)'
 record=Method(name,BYTEARRAY if name=='copy'else'int'if name=='pop'else'none',error)
 if name=='resize':
  model.exceptions.require(node)
 if not error and name=='resize':
  from .native_classes import InstanceType
  from .native_types import alternatives
  if any(isinstance(kind,InstanceType) for kind in alternatives(shape(arguments[0]))):
   raise ClassUnsupported(node,'bytearray.resize size needs a source __index__ conversion adapter',
                          proof='bytearray resize signed-size argument')
 if not error and name=='extend'and shape(arguments[0])not in {BYTEARRAY,'bytes'}:
  from .native_classes import domain,InstanceType
  from .native_types import alternatives
  kinds=alternatives(shape(arguments[0]))or()
  if any(isinstance(kind,InstanceType)or domain(kind)=='object'for kind in kinds):
   raise ClassUnsupported(node,'bytearray.extend() from a source iterable consults its length hint before iterating; that source length-hint protocol is not implemented for this extend form',proof='bytearray iterable extend source length hint')
  if any(domain(kind)in {'int','bool','int_bool','float','none','complex'}for kind in kinds):
   record.extend_error=True
  else:
   # bytearray_extend collects every byte into a temporary first, so a bad item leaves the receiver unchanged.
   record.source=model.iterators.source(plan,node,arguments[0],('bytearray_extend',),environment=environment)
   model.iterators.demand(plan,node,model.cell_for_kind(record.source),environment)
 if not hasattr(model,'native_bytearray_methods'):model.native_bytearray_methods={}
 model.native_bytearray_methods[plan.index,id(node)]=record
 return model.remember(plan,node,model.cell(plan,node,record.result))


def emit_method(emitter,node):
 from .native_classes import Expression
 from .native import _string
 from .call_semantics import normalize_call
 record=getattr(emitter.model,'native_bytearray_methods',{}).get((emitter.plan.index,id(node)))
 if record is None:return None
 setup,owner=emitter.capture(emitter.expression(node.func.value));arguments=[]
 check_resize=(emitter.at(f'class_bytearray_check_resize(&{owner.code})',node)+';'
               if getattr(emitter.model,'native_memoryview_required',False) else '')
 for argument in normalize_call(node).evaluation_order:
  before,value=emitter.capture(emitter.expression(argument.expression));setup+=before;arguments.append(value)
 if record.error:result=failure(emitter,node,record.result,_string(record.error)+'.to_owned()')
 elif record.name=='append':
  raw=emitter.fresh();code='let '+raw+'='+pack(emitter,node,arguments[0])+';'+emitter.at('class_bytearray_append(&'+owner.code+','+raw+')',node)+';'
  result=Expression('{'+code+'}','none')
 elif record.name=='extend'and record.extend_error:
  from .native_class_builtins import _type_name
  result=failure(emitter,node,'none','format!("TypeError: can\'t extend bytearray with {}",'+_type_name(emitter,arguments[0],node)+')')
 elif record.name=='extend'and record.source is not None:
  before,values=materialize(emitter,node,arguments[0],record.source)
  result=Expression('{'+before+emitter.at('class_bytearray_concat(&'+owner.code+',&'+values+',true)',node)+';}','none')
 elif record.name=='extend':
  source=arguments[0];raw=emitter.fresh();code='let '+raw+'='+('('+source.code+').clone()'if source.kind=='bytes'else'('+source.code+').0.borrow().clone()')+';'+emitter.at('class_bytearray_concat(&'+owner.code+',&'+raw+',true)',node)+';'
  result=Expression('{'+code+'}','none')
 elif record.name=='pop':
  from .native_index_conversion import ssize_index
  index=ssize_index(emitter,node,arguments[0])if arguments else'-1_isize'
  held,data,position=emitter.fresh(),emitter.fresh(),emitter.fresh()
  empty=emitter.at('Err::<u8,String>("IndexError: pop from empty bytearray".to_owned())',node)
  outside=emitter.at('Err::<u8,String>("IndexError: pop index out of range".to_owned())',node)
  code=('{let '+held+':isize='+index+';let mut '+data+'='+owner.code+'.0.borrow_mut();if '+data+'.is_empty(){'+empty+'}else{'
        'let '+position+'=if '+held+'<0{'+data+'.len() as i128+'+held+' as i128}else{'+held+' as i128};'
        'if '+position+'<0||'+position+'>='+data+'.len() as i128{'+outside+'}else{'+check_resize+data+'.remove('+position+' as usize)}}}')
  value='Int::from_i128(('+code+') as i128)'if emitter.model.integer=='bigint'else'(('+code+') as NativeInt)'
  result=Expression(value,'int')
 elif record.name=='insert':
  held,raw,data=emitter.fresh(),emitter.fresh(),emitter.fresh()
  from .native_index_conversion import ssize_index
  code=('let '+held+':isize='+ssize_index(emitter,node,arguments[0])+';let '+raw+'='+pack(emitter,node,arguments[1])+';'
        '{'+check_resize+'let mut '+data+'='+owner.code+'.0.borrow_mut();let length='+data+'.len() as i128;'
        'let position=if ('+held+' as i128)<0{('+held+' as i128+length).max(0)}else{('+held+' as i128).min(length)};'
        +emitter.at(data+'.try_reserve(1).map_err(|_|"MemoryError".to_owned())',node)+';'+data+'.insert(position as usize,'+raw+');}')
  result=Expression('{'+code+'}','none')
 elif record.name=='resize':
  from .native_index_conversion import ssize_index
  size=ssize_index(emitter,node,arguments[0])
  result=Expression(emitter.at(f'class_bytearray_resize(&{owner.code},{size})',node),'none')
 elif record.name=='remove':
  raw,data,found=emitter.fresh(),emitter.fresh(),emitter.fresh()
  missing=emitter.at('Err::<usize,String>("ValueError: value not found in bytearray".to_owned())',node)
  code=('let '+raw+'='+pack(emitter,node,arguments[0])+';{let mut '+data+'='+owner.code+'.0.borrow_mut();'
        'let '+found+'=match '+data+'.iter().position(|byte|*byte=='+raw+'){Some(value)=>value,None=>'+missing+'};'+check_resize+data+'.remove('+found+');}')
  result=Expression('{'+code+'}','none')
 elif record.name=='copy':
  data=emitter.fresh();result=Expression('{let '+data+'='+owner.code+'.0.borrow().clone();class_bytearray_new('+data+')}',BYTEARRAY)
 else:
  if record.name=='clear'and check_resize:
   setup+='if !'+owner.code+'.0.borrow().is_empty(){'+check_resize+'}'
  code=owner.code+'.0.borrow_mut().'+record.name+'();'
  result=Expression('{'+code+'}','none')
 return Expression('{'+setup+result.code+'}',record.result)
