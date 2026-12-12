"""Typed functools.cache and lru_cache on module functions.

The decorated name is bound once to the memoizing wrapper and is only called
directly, so every call site can consult the wrapper's table before entering
the function frame. A hit returns the stored result without a Python frame,
as CPython's C wrapper does; a miss calls the function and stores its result
only after normal completion. Keys are the exact positional argument tuple.
"""
import ast
from dataclasses import dataclass
from types import SimpleNamespace

from .native_types import TupleType


@dataclass
class CachedFunction:
    name: str
    decorator: ast.expr
    table: str
    maxsize: int | None
    layout: tuple | None = None
    methods: bool = False
    shapes: dict | None = None


def candidate(node):
    """Defer one decorator whose identity can only be proved with bindings."""
    if not isinstance(node,ast.FunctionDef)or len(node.decorator_list)!=1:return None
    decorator=node.decorator_list[0]
    target=decorator.func if isinstance(decorator,ast.Call)else decorator
    return decorator if isinstance(target,(ast.Name,ast.Attribute))else None


def _unsupported(node,reason):
    from .native_classes import ClassUnsupported
    return ClassUnsupported(node,reason,operation='cached function decorator',proof='native memoized function wrapper')


def _identity(model,plan,target,environment):
    from .native_module_calls import BuiltinRef
    linker=getattr(model,'module_linker',None)
    cell=None if linker is None else linker.pure_cell(plan,target,environment)
    root=None if cell is None else cell.root()
    if root is None or root.tag!='function'or len(root.args)!=1:return None
    identity=root.args[0]
    if isinstance(identity,BuiltinRef)and identity.module=='functools'and identity.name in {'cache','lru_cache'}:
        return identity.name
    return None


def _capacity(decorator,name):
    if not isinstance(decorator, ast.Call):
        return None if name == 'cache' else 128
    if name == 'cache':
        raise _unsupported(decorator, 'use functools.cache as a bare decorator')
    fields = dict(zip(('maxsize', 'typed'), decorator.args))
    if len(decorator.args) > 2:
        raise _unsupported(decorator, 'lru_cache accepts at most maxsize and typed')
    for keyword in decorator.keywords:
        if keyword.arg not in {'maxsize', 'typed'} or keyword.arg in fields:
            raise _unsupported(keyword, 'lru_cache needs one explicit value for each of maxsize and typed')
        fields[keyword.arg] = keyword.value
    typed = fields.get('typed')
    if typed is not None and not (isinstance(typed, ast.Constant) and typed.value is False):
        raise _unsupported(typed, 'lru_cache supports typed=False; typed cache keys are not implemented')
    size = fields.get('maxsize')
    if size is None:
        return 128
    sign = 1
    if isinstance(size, ast.UnaryOp) and isinstance(size.op, (ast.UAdd, ast.USub)):
        sign = -1 if isinstance(size.op, ast.USub) else 1
        size = size.operand
    elif isinstance(size, ast.Constant) and size.value is None:
        return None
    if isinstance(size, ast.Constant) and isinstance(size.value, int):
        value = max(0, sign * size.value)
        if value <= (1 << 63) - 1:
            return value
    raise _unsupported(decorator, 'lru_cache maxsize needs a literal integer within signed 64-bit range or None')


def validate(model,plan,node,function,environment):
    decorator=function.cache_decorator
    target=decorator.func if isinstance(decorator,ast.Call)else decorator
    name=_identity(model,plan,target,environment)
    if name is None:
        if function.source_decorators:
            getattr(model, 'native_cached_functions', {}).pop(function.index, None)
            return
        raise _unsupported(decorator,'decorator calls can replace the function object at definition time; only canonical functools.cache and lru_cache wrappers are implemented natively')
    maxsize = _capacity(decorator, name)
    units=getattr(model.unit,'source_units',None)
    owner=model.unit.original_unit(node).tree if units is not None else model.tree
    if not(model.is_module_plan(plan)and node in owner.body):
        raise _unsupported(decorator,'a cached function must be defined once by a top-level module statement; a fresh cache for each execution of a nested or repeated definition is not implemented')
    arguments=node.args
    if arguments.posonlyargs or arguments.vararg or arguments.kwonlyargs or arguments.kwarg:
        raise _unsupported(decorator,'cache keys are the exact passed arguments; only plain positional parameters (with or without defaults) are implemented')
    key=model.definition_name(node)
    unit=model.unit
    parents={}
    trees=[value.tree for value in units]if units is not None else[model.tree]
    for tree in trees:
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):parents[id(child)]=parent
    for item in(item for tree in trees for item in ast.walk(tree)):
        if item is node:continue
        if isinstance(item,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))and model.definition_name(item)==key:
            raise _unsupported(item,'the cached function name is rebound by another definition; wrapper identity across rebinding is not implemented')
        if not isinstance(item,ast.Name):continue
        try:resolved=unit.name_for(item)
        except KeyError:continue
        if resolved!=key:continue
        parent=parents.get(id(item))
        if not isinstance(item.ctx,ast.Load):
            raise _unsupported(item,'the cached function name is rebound or deleted; wrapper identity across rebinding is not implemented')
        if _wrapper_method(model,parents,item,parent,function):continue
        if not(isinstance(parent,ast.Call)and parent.func is item):
            raise _unsupported(item,'the cache wrapper is used as a value; its first-class object protocol (cache_info, cache_clear, repr, passing) is not implemented')
        if any(keyword.arg is None for keyword in parent.keywords)or any(isinstance(value,ast.Starred)for value in parent.args):
            raise _unsupported(parent,'cache keys distinguish expanded argument spellings; explicit positional and keyword arguments are implemented')
    sites=getattr(model,'native_cached_functions',None)
    if sites is None:sites=model.native_cached_functions={}
    sites[function.index]=CachedFunction(key,decorator,'CLASS_CACHE_'+str(function.index),maxsize)


INFO_FIELDS=frozenset({'hits','misses','maxsize','currsize'})


def _wrapper_method(model,parents,item,parent,function):
    """``f.cache_clear()`` and ``f.cache_info().<field>`` on the wrapper; other uses stay rejected."""
    if not(isinstance(parent,ast.Attribute)and parent.value is item and parent.attr in {'cache_clear','cache_info'}):return False
    call=parents.get(id(parent))
    if not(isinstance(call,ast.Call)and call.func is parent and not call.args and not call.keywords):
        raise _unsupported(parent,'cache_clear and cache_info are implemented as direct argument-free calls on the wrapper')
    methods=getattr(model,'native_cache_methods',None)
    if methods is None:methods=model.native_cache_methods={}
    if parent.attr=='cache_clear':
        methods[id(call)]=(function.index,'clear');return True
    field=parents.get(id(call))
    if not(isinstance(field,ast.Attribute)and field.value is call and field.attr in INFO_FIELDS and isinstance(field.ctx,ast.Load)):
        raise _unsupported(call,'the CacheInfo named tuple is implemented only through a direct field read (hits, misses, maxsize, currsize)')
    methods[id(field)]=(function.index,field.attr)
    return True


def method_site(model,node):
    return getattr(model,'native_cache_methods',{}).get(id(node))


def analyze_method(model,plan,node):
    site=method_site(model,node)
    if site is None:return None
    record = model.native_cached_functions[site[0]]
    is_none = site[1] == 'clear' or (site[1] == 'maxsize' and record.maxsize is None)
    return model.cell(plan,node,'none' if is_none else 'int')


def emit_method(emitter,node):
    from .native_classes import Expression
    site=method_site(emitter.model,node)
    if site is None:return None
    record=cached(emitter.model,SimpleNamespace(index=site[0]))
    record.methods=True
    table=record.table
    if site[1]=='clear':
        clear=table+'.with(|table|table.borrow_mut().clear());'if record.layout is not None else''
        return Expression('{'+clear+table+'_HITS.with(|count|count.set(0));'+table+'_MISSES.with(|count|count.set(0));()}','none')
    if site[1]=='maxsize':
        if record.maxsize is None:return Expression('()','none')
        return Expression(emitter.literal(record.maxsize),'int')
    if site[1]=='currsize':
        size=table+'.with(|table|table.borrow().len())'if record.layout is not None else'0_usize'
        return Expression('class_from_usize('+size+')','int')
    return Expression('class_from_usize('+table+'_'+site[1].upper()+'.with(|count|count.get()))','int')


def guard_value(result,node):
    """A canonical cache factory is admitted only as a resolved decorator."""
    from .native_module_calls import BuiltinRef
    root=result.root()if hasattr(result,'root')else None
    if root is None or root.tag!='function'or len(root.args)!=1:return
    identity=root.args[0]
    if isinstance(identity,BuiltinRef)and identity.module=='functools'and identity.name in {'cache','lru_cache'}:
        raise _unsupported(node,f'functools.{identity.name} is lowered only as the decorator of a module-level function that is called directly; a first-class cache factory or wrapper object is not implemented')


def require_validated(model):
    """Every admitted decorator must have been proved before emission."""
    records=getattr(model,'native_cached_functions',{})
    for plan in model.plans:
        decorator=getattr(plan,'cache_decorator',None)
        if decorator is not None and not plan.source_decorators and plan.index not in records:
            raise _unsupported(decorator,'a cached function must be defined once by a top-level module statement; a fresh cache for each execution of a nested or repeated definition is not implemented')


def cached(model,function):
    return getattr(model,'native_cached_functions',{}).get(getattr(function,'index',None))


SCALARS = frozenset({'int','bool','int_bool','str','none'})


def _key_kind(kind):
    from .native_types import alternatives
    if isinstance(kind,TupleType)and not getattr(kind,'_native_named_tuple',False):return all(_key_kind(field)for field in kind.fields)
    from .native_types import TupleSequenceType
    # A runtime-length tuple keys by its items in order, like a fixed tuple.
    if type(kind)is TupleSequenceType:return _key_kind(kind.element)
    if kind in SCALARS:return True
    choices=alternatives(kind)
    if len(choices)>1 and set(choices)<=SCALARS:return True
    # Several tuple layouts of one call parameter share a key when they normalize alike.
    return len(choices)>1 and all(isinstance(choice,TupleType)and _key_kind(choice)for choice in choices)and len({_normal(choice)for choice in choices})==1


def _normal(kind):
    if isinstance(kind,TupleType):return tuple(_normal(field)for field in kind.fields)
    return 'int'if kind in {'int','bool','int_bool'}else kind


def _key_type(emitter,kind):
    """Hash-table key layout: equal ints and bools (True == 1) share one integer key; unions are
    (tag, integer, text) with tag 0 for None, 1 for integers and booleans, 2 for str."""
    if isinstance(kind,TupleType):return '('+''.join(_key_type(emitter,field)+','for field in kind.fields)+')'
    from .native_types import TupleSequenceType
    if type(kind)is TupleSequenceType:return 'Vec<'+_key_type(emitter,kind.element)+'>'
    if kind in {'int','bool','int_bool'}:return emitter.rust_type('int')
    if kind in SCALARS:return emitter.rust_type(kind)
    from .native_types import alternatives
    choices=alternatives(kind)
    if all(isinstance(choice,TupleType)for choice in choices):return _key_type(emitter,choices[0])
    return '(u8,'+emitter.rust_type('int')+',String)'


def _key_value(emitter,kind,code):
    from .native_classes import Expression
    from .native_unions import project
    if isinstance(kind,TupleType):
        held=emitter.fresh()
        fields=''.join(_key_value(emitter,field,'('+held+').'+str(index)+'.clone()')+','for index,field in enumerate(kind.fields))
        return '{let '+held+'='+code+';('+fields+')}'
    from .native_types import TupleSequenceType
    if type(kind)is TupleSequenceType:
        held,item=emitter.fresh(),emitter.fresh()
        value=_key_value(emitter,kind.element,'('+item+').clone()')
        return '{let '+held+'='+code+';'+held+'.as_slice().iter().map(|'+item+'|'+value+').collect::<Vec<_>>()}'
    if kind in {'bool','int_bool'}:return emitter.number(Expression('('+code+')',kind))
    if kind in SCALARS:return code
    from .native_types import alternatives
    if all(isinstance(choice,TupleType)for choice in alternatives(kind)):
        return project(kind,'('+code+')',lambda choice,text:_key_value(emitter,choice,'('+text+').clone()'))
    zero=emitter.literal(0)
    def branch(choice,text):
        if choice=='none':return '(0_u8,'+zero+',String::new())'
        if choice=='str':return '(2_u8,'+zero+',('+text+').as_str().to_owned())'
        return '(1_u8,'+emitter.number(Expression('('+text+').clone()',choice))+',String::new())'
    return project(kind,'('+code+')',branch)


def _bare(emitter,kind,code):
    """_make_key keys a lone positional argument by itself only when it is exactly int or str."""
    from .native_unions import project
    if kind in {'int','str'}:return 'true'
    if kind=='int_bool':return 'matches!('+code+',NativeScalar::Int(_))'
    if isinstance(kind,TupleType)or kind in SCALARS:return 'false'
    return project(kind,'('+code+')',lambda choice,text:'true'if choice in {'int','str'}else'matches!('+text+',NativeScalar::Int(_))'if choice=='int_bool'else'false')


def _value_kind(kind):
    from .native_types import TupleSequenceType
    if isinstance(kind,TupleType)and not getattr(kind,'_native_named_tuple',False):return all(_value_kind(field)for field in kind.fields)
    # A runtime-length tuple is a shared Rc: every hit returns the same tuple object.
    if type(kind)is TupleSequenceType:return _value_kind(kind.element)
    from .native_types import UnionType,NullableType
    # A union of immutable values (int ** int is int or float) is a copied value too.
    if isinstance(kind,UnionType):return all(_value_kind(choice)for choice in kind.alternatives)
    if isinstance(kind,NullableType):return _value_kind(kind.value)
    return kind in {'int','bool','int_bool','str','none','float'}


def _shared_handle(emitter,kind):
    """A builtin list stored as one Rc handle (ClassList): every hit clones the
    handle, so all callers share the cached object as with CPython's cache."""
    from .native_classes import domain
    from .native_types import alternatives
    if len(alternatives(kind))!=1 or domain(kind)!='list':return False
    return emitter.rust_type(kind).startswith('ClassList<')


def wrap(emitter,node,record,callee,parameters,arguments,call):
    """Look up the captured argument tuple before the call enters a frame."""
    from .native_classes import shape
    table = record.table
    hits = f'{table}_HITS.with(|count|count.set(count.get()+1));'
    misses = f'{table}_MISSES.with(|count|count.set(count.get()+1));'
    if record.maxsize == 0:
        record.methods = True
        return f'{{{misses}{call}}}'
    kinds=[shape(callee.arguments[name])for name in parameters]
    result=shape(callee.result)
    if not all(_key_kind(kind)for kind in kinds):
        raise _unsupported(node,'this cache key needs Python hash/equality for its argument types (for example float or mixed int/bool keys that compare equal); only exact int, bool, str, None and tuples of them are implemented')
    if not _value_kind(result)and not _shared_handle(emitter,result):
        raise _unsupported(node,'the cached result is a mutable or identity-bearing object that every hit must share; only immutable scalar and tuple results and shared list handles are implemented')
    # _make_key: the call shape (positional count and keyword order) is part of the key,
    # so f(3), f(3, 0) and f(3, bias=0) are distinct entries even when defaults agree.
    if record.shapes is None:record.shapes={}
    shape=(len(node.args),tuple(keyword.arg for keyword in node.keywords))
    shape_id=record.shapes.setdefault(shape,len(record.shapes))
    key_type='(u32,bool,'+''.join(_key_type(emitter,kind)+','for kind in kinds)+')'
    layout=(key_type,emitter.rust_type(result))
    if record.layout is not None and record.layout!=layout:
        raise _unsupported(node,'calls of this cached function use different native argument layouts; one shared table for several specializations is not implemented')
    record.layout=layout
    key,hit,value=emitter.fresh(),emitter.fresh(),emitter.fresh()
    # Typed bindings let Rust infer optional/union argument layouts inside the key projections.
    typed=[emitter.fresh()for _ in arguments]
    bindings=''.join('let '+name+':&'+emitter.rust_type(kind)+'=&('+argument+');'for name,kind,argument in zip(typed,kinds,arguments))
    arguments=['(*'+name+')'for name in typed]
    bare=_bare(emitter,kinds[0],arguments[0])if shape==(1,())else'false'
    tuple_code='('+str(shape_id)+'_u32,'+bare+','+''.join(_key_value(emitter,kind,argument+'.clone()')+','for kind,argument in zip(kinds,arguments))+')'
    lookup = f'table.borrow().get(&{key}).cloned()' if record.maxsize is None else f'table.borrow_mut().get(&{key})'
    return (f'{{let {key}={{{bindings}{tuple_code}}};match {table}.with(|table|{lookup}){{Some({hit})=>{{{hits}{hit}}},'
            f'None=>{{{misses}let {value}={call};{table}.with(|table|table.borrow_mut().insert({key},{value}.clone()));{value}}}}}}}')


HASHER=r'''
#[derive(Default)]
struct ClassCacheHasher{state:u64}
impl ClassCacheHasher{#[inline]fn absorb(&mut self,value:u64){let product=((self.state^value)as u128)*0xa0761d6478bd642f_u128;self.state=(product as u64)^((product>>64)as u64);}}
impl std::hash::Hasher for ClassCacheHasher{
 #[inline]fn finish(&self)->u64{self.state}
 fn write(&mut self,bytes:&[u8]){self.absorb(bytes.len()as u64);for chunk in bytes.chunks(8){let mut word=[0_u8;8];word[..chunk.len()].copy_from_slice(chunk);self.absorb(u64::from_le_bytes(word));}}
 #[inline]fn write_u8(&mut self,value:u8){self.absorb(value as u64)}
 #[inline]fn write_u64(&mut self,value:u64){self.absorb(value)}
 #[inline]fn write_i64(&mut self,value:i64){self.absorb(value as u64)}
 #[inline]fn write_usize(&mut self,value:usize){self.absorb(value as u64)}
 #[inline]fn write_i128(&mut self,value:i128){self.absorb(value as u64);self.absorb((value>>64)as u64)}
}
type ClassCacheBuild=std::hash::BuildHasherDefault<ClassCacheHasher>;
'''


BOUNDED = r'''
type ClassCacheKey<K> = std::rc::Rc<K>;
struct ClassCacheEntry<K, V> {
    key: ClassCacheKey<K>,
    value: V,
    prev: Option<usize>,
    next: Option<usize>,
}
struct ClassBoundedCache<K, V> {
    indices: std::collections::HashMap<ClassCacheKey<K>, usize, ClassCacheBuild>,
    entries: Vec<ClassCacheEntry<K, V>>,
    first: Option<usize>,
    last: Option<usize>,
    capacity: u64,
}
impl<K: Eq + std::hash::Hash, V: Clone> ClassBoundedCache<K, V> {
    fn new(capacity: u64) -> Self {
        Self { indices: std::collections::HashMap::default(), entries: Vec::new(), first: None, last: None, capacity }
    }
    fn unlink(&mut self, index: usize) {
        let prev = self.entries[index].prev;
        let next = self.entries[index].next;
        if let Some(prev) = prev { self.entries[prev].next = next; } else { self.first = next; }
        if let Some(next) = next { self.entries[next].prev = prev; } else { self.last = prev; }
    }
    fn append(&mut self, index: usize) {
        self.entries[index].prev = self.last;
        self.entries[index].next = None;
        if let Some(last) = self.last { self.entries[last].next = Some(index); } else { self.first = Some(index); }
        self.last = Some(index);
    }
    fn get(&mut self, key: &K) -> Option<V> {
        let index = *self.indices.get(key)?;
        if self.last != Some(index) {
            self.unlink(index);
            self.append(index);
        }
        Some(self.entries[index].value.clone())
    }
    fn insert(&mut self, key: K, value: V) {
        // A recursive miss may have filled this key while the wrapper called the function.
        if self.indices.contains_key(&key) { return; }
        let key = std::rc::Rc::new(key);
        let entry = ClassCacheEntry { key: key.clone(), value, prev: None, next: None };
        let index = if self.entries.len() as u64 == self.capacity {
            let oldest = self.first.unwrap();
            self.unlink(oldest);
            self.indices.remove(self.entries[oldest].key.as_ref());
            self.entries[oldest] = entry;
            oldest
        } else {
            let index = self.entries.len();
            self.entries.push(entry);
            index
        };
        self.append(index);
        self.indices.insert(key, index);
    }
    fn len(&self) -> usize { self.entries.len() }
    fn clear(&mut self) {
        self.indices.clear();
        self.entries.clear();
        self.first = None;
        self.last = None;
    }
}
'''


def runtime(source,model):
    tables=[record for record in getattr(model,'native_cached_functions',{}).values()if record.layout is not None or record.methods]
    if not tables:return source
    pieces=[HASHER] if any(record.layout is not None for record in tables) else []
    if any(record.layout is not None and record.maxsize is not None for record in tables):
        pieces.append(BOUNDED)
    for record in tables:
        if record.layout is not None:
            key,value=record.layout
            if record.maxsize is None:
                table_type = f'std::collections::HashMap<{key},{value},ClassCacheBuild>'
                initializer = 'std::collections::HashMap::default()'
            else:
                table_type = f'ClassBoundedCache<{key},{value}>'
                initializer = f'ClassBoundedCache::new({record.maxsize}_u64)'
            pieces.append(f'thread_local!{{static {record.table}:std::cell::RefCell<{table_type}>=std::cell::RefCell::new({initializer});}}\n')
        pieces.append(f'thread_local!{{static {record.table}_HITS:std::cell::Cell<usize>=std::cell::Cell::new(0);static {record.table}_MISSES:std::cell::Cell<usize>=std::cell::Cell::new(0);}}\n')
    if model.integer=='bigint'and'impl std::hash::Hash for Int 'not in source and'impl std::hash::Hash for Int{'not in source:
        from .native_key_containers import BIG_HASH
        pieces.append(BIG_HASH)
    return source+''.join(pieces)
