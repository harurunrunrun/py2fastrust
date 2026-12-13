"""Writable one-dimensional unsigned-byte exports of native bytearrays."""

from dataclasses import dataclass

from .native_bytearray import BYTEARRAY
from .native_types import EMPTY, EmptyType, TupleSequenceType, TupleType, alternatives


@dataclass(frozen=True)
class MemoryViewType:
    _native_memoryview = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_python_type_name = 'memoryview'
    _native_kind_tag = 'memoryview_bytearray'
    _native_owned_kinds = (BYTEARRAY,)
    rust = 'ClassMemoryView'


MEMORYVIEW = MemoryViewType()
VALID_INTEGERS = frozenset({'int', 'bool', 'int_bool'})
NONBUFFERS = frozenset({'none', 'int', 'bool', 'int_bool', 'float', 'complex',
                        'tuple', 'tuple_sequence', 'list', 'range', 'dict', 'set', 'deque', 'iterator', 'function'})


def constructor_argument(arguments, keywords):
    count = len(arguments) + len(keywords)
    if count > 1:
        label = 'keyword argument' if not arguments else 'argument'
        return None, f'TypeError: memoryview() takes at most 1 {label} ({count} given)'
    keyword = dict(keywords)
    if not arguments and 'object' not in keyword:
        return None, "TypeError: memoryview() missing required argument 'object' (pos 1)"
    return arguments[0] if arguments else keyword['object'], None


def analyze_constructor(model, node, arguments, keywords, factory):
    from .native_bytearray import retain
    from .native_classes import ClassUnsupported, domain, shape

    value, error = constructor_argument(arguments, keywords)
    if error:return factory(EMPTY)
    for kind in alternatives(shape(value)):
        if kind is None or kind == BYTEARRAY or isinstance(kind, EmptyType) or domain(kind) in NONBUFFERS:
            continue
        raise ClassUnsupported(node, 'memoryview() currently supports the writable unsigned-byte buffer of a bytearray; this exporter needs another buffer layout',
                               types=(('exporter', kind),), proof='native writable bytearray buffer export')
    retain(model)
    model.native_memoryview_required = True
    return factory(MEMORYVIEW)


def emit_constructor(emitter, node, arguments, keywords, wanted):
    from .native import _string
    from .native_classes import Expression
    from .native_class_builtins import _error, _type_name
    from .native_unions import project

    value, error = constructor_argument(arguments, keywords)
    if error:return _error(emitter, node, wanted, _string(error) + '.to_owned()')

    def branch(kind, code):
        if isinstance(kind, EmptyType):return 'native_empty::<ClassMemoryView>(' + code + ')'
        if kind == BYTEARRAY:return emitter.at(f'class_memoryview_new(&({code}))', node)
        name = _type_name(emitter, Expression(code, kind), node)
        return _error(emitter, node, MEMORYVIEW,
                      f'format!("TypeError: memoryview: a bytes-like object is required, not \'{{}}\'",{name})').code

    code = project(value.kind, value.code, branch)
    return Expression(emitter.coerce(Expression(code, MEMORYVIEW), wanted, node), wanted)


def analyze_method(model, plan, node, owner):
    from .native_classes import ClassUnsupported, shape

    if shape(owner) != MEMORYVIEW:return None
    if node.func.attr == 'release':return model.cell(plan, node, 'none')
    raise ClassUnsupported(node, f'memoryview.{node.func.attr}() needs an unsupported view operation; release() is implemented',
                           proof='native writable memoryview method')


def emit_method(emitter, node, owner, arguments, keywords, wanted):
    from .native import _string
    from .native_classes import Expression
    from .native_class_builtins import _error

    error = None
    if keywords:error = 'TypeError: memoryview.release() takes no keyword arguments'
    elif arguments:error = f'TypeError: memoryview.release() takes no arguments ({len(arguments)} given)'
    if error:return _error(emitter, node, wanted, _string(error) + '.to_owned()')
    return Expression(f'class_memoryview_release(&({owner.code}))', 'none')


def analyze_index(model, plan, node, owner, index, value=None):
    from .native_classes import ClassUnsupported, InstanceType, shape

    if shape(owner) != MEMORYVIEW:return None
    if any(isinstance(part, (InstanceType, TupleType, TupleSequenceType)) for part in alternatives(shape(index))):
        raise ClassUnsupported(node, 'memoryview indexing currently supports single integer indices; tuple indexing and custom __index__ are not implemented',
                               proof='single unsigned-byte memoryview index')
    if value is not None:check_store(node, value)
    else:
        if not hasattr(model, 'native_memoryview_reads'):model.native_memoryview_reads = set()
        model.native_memoryview_reads.add((plan.index, id(node)))
    return model.cell(plan, node, 'int')


def check_store(node, value):
    from .native_classes import ClassUnsupported, InstanceType, shape

    if any(isinstance(part, InstanceType) for part in alternatives(shape(value))):
        raise ClassUnsupported(node, 'memoryview byte assignment needs the value’s custom __index__ protocol',
                               proof='builtin unsigned-byte memoryview value')


def captured_store(model, plan, node, value):
    if (plan.index, id(node)) not in getattr(model, 'native_memoryview_reads', ()):return False
    check_store(node, value)
    return True


def emit_index(emitter, node, view, index, *, value=None):
    from .native_classes import Expression
    from .native_unions import project

    owner, position, key = (emitter.fresh() for _ in range(3))
    active = emitter.at(f'class_memoryview_owner(&({view.code}))', node)

    def convert_index(kind, code):
        if isinstance(kind, EmptyType):return f'native_empty::<isize>({code})'
        if kind not in VALID_INTEGERS:
            return emitter.at('Err::<isize,String>("TypeError: memoryview: invalid slice key".to_owned())', node)
        number = emitter.number(Expression(code, kind))
        return emitter.at(f'class_bytearray_key(&({number}))', node)

    offset = emitter.at(f'class_memoryview_position({owner}.0.borrow().len(),{key})', node)
    setup = (f'let {owner}={active};let {key}={project(index.kind,index.code,convert_index)};'
             f'let {position}={offset};')
    if value is None:
        byte = emitter.fresh()
        return Expression(f'{{{setup}let {byte}={owner}.0.borrow()[{position}];class_from_usize({byte} as usize)}}','int')

    def pack(kind, code):
        if isinstance(kind, EmptyType):return f'native_empty::<u8>({code})'
        if kind not in VALID_INTEGERS:
            return emitter.at('Err::<u8,String>("TypeError: memoryview: invalid type for format \'B\'".to_owned())', node)
        number = emitter.number(Expression(code, kind))
        return emitter.at(f'class_bytearray_pack(&({number})).map_err(|_|"ValueError: memoryview: invalid value for format \'B\'".to_owned())', node)

    raw = emitter.fresh()
    return Expression(f'{{{setup}let {raw}={project(value.kind,value.code,pack)};{owner}.0.borrow_mut()[{position}]={raw};}}','none')


def length(emitter, node, value):
    call = f'class_memoryview_len(&({value.code}))'
    if node is not None:return emitter.at(call, node)
    return f'native_at({call},1,{emitter.location_code()})?'


def comparison(emitter, operator, left, right, node):
    import ast
    from .native_classes import ClassUnsupported

    if MEMORYVIEW not in {left.kind, right.kind}:return None
    if isinstance(operator,(ast.Is,ast.IsNot)):
        code = f'Rc::ptr_eq(&({left.code}).0,&({right.code}).0)' if left.kind == right.kind else 'false'
        return ('!' if isinstance(operator,ast.IsNot) else '') + code
    raise ClassUnsupported(node, 'memoryview comparison requires a buffer equality or membership adapter',
                           proof='native memoryview comparison protocol')


class MemoryViewCursor:
    """memory_iter over a one-dimensional 'B' view: each step checks the view is not released."""
    @staticmethod
    def owned(record):
        from .native_classes import shape
        return (shape(record.source),)

    @staticmethod
    def demand(registry, plan, node, record, environment, active):return record.element

    @staticmethod
    def may_call(registry, record, seen):return False

    @staticmethod
    def fields(emitter, record):return 'view:Option<ClassMemoryView>,index:usize'

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_classes import Expression
        state, view, owner, item = (emitter.fresh() for _ in range(4))
        checked = emitter.at(f'class_memoryview_owner(&{view})', node)
        decoded = 'Int::from_i128(byte as i128)' if emitter.model.integer == 'bigint' else 'byte as NativeInt'
        read = f'{{let {owner}={checked};let found={owner}.0.borrow().get({state}.index).copied().map(|byte|{decoded});found}}'
        return Expression(f'{{let mut {state}={value.code}.borrow_mut();let {item}=match {state}.view.clone(){{Some({view})=>{read},None=>None}};'
                          f'match {item}{{Some(value)=>{{{state}.index+=1;Some(value)}},None=>{{{state}.view=None;None}}}}}}', 'int')


def source_cursor(registry, plan, node, value, identity, operation):
    from .native_classes import shape
    if shape(value) != MEMORYVIEW or operation != 'source':return None
    record = registry._record(plan, node, 'memoryview_source', identity)
    record.adapter = MemoryViewCursor
    registry._contribute(record.source, value, node)
    registry._contribute(record.element, registry.model.cell_for_kind('int'), node)
    registry.model.exceptions.require(node)
    return record.kind


def construct_cursor(registry, emitter, node, value, kind):
    from .native_classes import Expression
    if value.kind != MEMORYVIEW:return None
    if kind is None:
        site = registry.sites.get((emitter.plan.index, id(node), 'memoryview_source', None))
        kind = site.kind if site is not None else None
    if kind is None or getattr(kind.record, 'adapter', None) is not MemoryViewCursor:return None
    kind.record.emitted = True
    setup, view = emitter.capture(value)
    # iter(view) itself fails on a released view.
    check = emitter.at(f'class_memoryview_len(&({view.code}))', node)
    return Expression('{' + setup + 'let _=' + check + ';Rc::new(RefCell::new(ClassIteratorState_' + str(kind.index) + '{view:Some((' + view.code + ').clone()),index:0}))}', kind)


def runtime(model):
    if not getattr(model, 'native_memoryview_required', False):return ''
    return RUNTIME


RUNTIME = r'''
#[derive(Clone)]
struct ClassMemoryView(Rc<ClassMemoryViewState>);
struct ClassMemoryViewState{source:RefCell<Option<ClassByteArray>>}
fn class_memoryview_new(source:&ClassByteArray)->Result<ClassMemoryView,String>{
 let exports=&source.0.exports;
 exports.set(exports.get().checked_add(1).ok_or_else(||"OverflowError: too many buffer exports".to_owned())?);
 Ok(ClassMemoryView(Rc::new(ClassMemoryViewState{source:RefCell::new(Some(source.clone()))})))
}
fn class_memoryview_unexport(source:Option<ClassByteArray>){
 if let Some(source)=source{
  let exports=&source.0.exports;
  exports.set(exports.get()-1);
 }
}
impl Drop for ClassMemoryViewState{
 fn drop(&mut self){class_memoryview_unexport(self.source.get_mut().take());}
}
fn class_memoryview_release(view:&ClassMemoryView){
 class_memoryview_unexport(view.0.source.borrow_mut().take());
}
fn class_memoryview_owner(view:&ClassMemoryView)->Result<std::cell::Ref<'_,ClassByteArray>,String>{
 std::cell::Ref::filter_map(view.0.source.borrow(),Option::as_ref)
  .map_err(|_|"ValueError: operation forbidden on released memoryview object".to_owned())
}
fn class_memoryview_len(view:&ClassMemoryView)->Result<usize,String>{
 let owner=class_memoryview_owner(view)?;
 let length=owner.0.borrow().len();
 Ok(length)
}
fn class_memoryview_position(length:usize,index:isize)->Result<usize,String>{
 let position=if index<0{index as i128+length as i128}else{index as i128};
 if position<0||position>=length as i128{Err("IndexError: index out of bounds on dimension 1".to_owned())}
 else{Ok(position as usize)}
}
'''
