"""Thread-local Vec storage for settled module containers used only in place.

A main-module global qualifies when its single binding is a fresh list or
array allocation executed before any user code can run, and every read of the
name anywhere is an element load/store, ``append`` or ``len``. Nothing else can
observe the container object, so it needs no shared handle, no optional
namespace slot and no per-read clone. Each helper references the vector only
for its own operation and never calls user code or another helper while the
reference lives, and generated programs run on a single thread, so a plain
``static`` needs neither a runtime borrow flag nor thread-local access.
"""
import ast
from dataclasses import dataclass

from .native_types import ListType
from .references import BuiltinIdentity


@dataclass(frozen=True)
class Global:
    name: object
    index: int
    kind: object
    raw: str
    array: object = None


def _parents(tree):
    return {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def _own_nodes(plan):
    """Nodes evaluated by this plan, excluding nested function and class bodies."""
    stack = list(ast.iter_child_nodes(plan.node))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            # Decorators, defaults and bases run in the enclosing plan.
            stack.extend(getattr(node, 'decorator_list', ()))
            arguments = getattr(node, 'args', None)
            if arguments is not None:
                stack.extend(arguments.defaults)
                stack.extend(item for item in arguments.kw_defaults if item is not None)
            stack.extend(getattr(node, 'bases', ()))
            continue
        stack.extend(ast.iter_child_nodes(node))


def _fresh(node):
    if isinstance(node, (ast.List, ast.ListComp)):return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult) and isinstance(node.left, ast.List):return True
    if isinstance(node, ast.Call):
        callee = node.func
        if isinstance(callee, ast.Name) and callee.id in {'list', 'array'}:return True
        if isinstance(callee, ast.Attribute) and callee.attr == 'array' and isinstance(callee.value, ast.Name):return True
    return False


def _store_target(subscript, parent, parents):
    """Plain or unpacked assignment targets and augmented targets only."""
    while isinstance(parent, (ast.Tuple, ast.List)) and subscript in parent.elts:
        subscript, parent = parent, parents.get(id(parent))
    return (isinstance(parent, ast.Assign) and subscript in parent.targets
            or isinstance(parent, ast.AugAssign) and parent.target is subscript)


def _use_allowed(model, plan, node, parent, grandparent, parents=None):
    if isinstance(parent, ast.Subscript) and parent.value is node:
        if isinstance(parent.slice, ast.Slice) or isinstance(parent.ctx, ast.Del):return False
        if isinstance(parent.ctx, ast.Store) and not _store_target(parent, grandparent, parents or {}):return False
        index = model.records.get((plan.index, id(parent.slice)))
        from .native_classes import shape
        return index is not None and shape(index) in {'int', 'bool', 'int_bool'}
    if isinstance(parent, ast.Call) and parent.args == [node] and not parent.keywords:
        return model.builtin_identity(plan, parent.func, {}) == BuiltinIdentity('len')
    if (isinstance(parent, ast.Attribute) and parent.value is node and parent.attr == 'append'
            and isinstance(grandparent, ast.Call) and grandparent.func is parent
            and len(grandparent.args) == 1 and not grandparent.keywords
            and not isinstance(grandparent.args[0], ast.Starred)):
        return True
    return False


def prepare(model):
    cached = getattr(model, 'native_module_data', None)
    if cached is not None:return cached
    model.native_module_data = {}
    unit = model.unit
    if unit is None or model.integer not in {'i64', 'i128'}:return model.native_module_data
    from .native_constant_divisors import prelude_length, _binding_name
    from .native_classes import shape
    from .native_arrays import ArrayType
    prelude = prelude_length(unit)
    module = model.module
    fields = dict(model.namespace.fields())
    stores = {}
    for binding in unit.bindings:
        if binding.role not in {'load', 'parameter'}:
            stores.setdefault(binding.name, []).append(binding)
    candidates = {}
    for position, statement in enumerate(unit.tree.body[:prelude]):
        if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name) and _fresh(statement.value)):
            continue
        target = statement.targets[0]
        name = _binding_name(unit, target)
        found = stores.get(name, ())
        if len(found) != 1 or found[0].node != unit.ordinal(target):continue
        resolved = model.resolved_name(module, target)
        kind = fields.get(resolved)
        if isinstance(kind, ListType) and kind.element == 'int':raw = 'NativeInt';array = None
        elif isinstance(kind, ArrayType) and kind.element == 'int':raw = kind.raw;array = kind
        else:continue
        value = model.records.get((module.index, id(statement.value)))
        if value is None or shape(value) != kind:continue
        candidates[resolved] = (statement, kind, raw, array, position)
    if not candidates:return model.native_module_data
    rejected = set()
    seen = set()
    for plan in model.plans:
        if not plan.reachable:continue
        parents = _parents(plan.node)
        for node in _own_nodes(plan):
            if not isinstance(node, ast.Name) or node.id not in {model.display_name(name) for name in candidates}:continue
            if not model.namespace.owns(plan, node):continue
            resolved = model.resolved_name(plan, node)
            if resolved not in candidates:continue
            statement = candidates[resolved][0]
            if node is statement.targets[0]:continue
            if not isinstance(node.ctx, ast.Load):
                rejected.add(resolved);continue
            if plan is module and _statement_index(unit.tree, node) <= candidates[resolved][4]:
                rejected.add(resolved);continue
            parent = parents.get(id(node))
            if not _use_allowed(model, plan, node, parent, parents.get(id(parent)), parents):
                rejected.add(resolved);continue
            seen.add(resolved)
    for index, (resolved, (statement, kind, raw, array, _)) in enumerate(sorted(candidates.items(), key=lambda item: item[1][4])):
        if resolved in rejected:continue
        model.native_module_data[resolved] = Global(resolved, index, kind, raw, array)
    return model.native_module_data


def _statement_index(tree, node):
    for position, statement in enumerate(tree.body):
        for child in ast.walk(statement):
            if child is node:return position
    return -1


def selected(emitter, node):
    if not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load):return None
    data = prepare(emitter.model)
    if not data or not emitter.model.namespace.owns(emitter.plan, node):return None
    return data.get(emitter.model.resolved_name(emitter.plan, node))


def _store_value(emitter, item, value, node):
    if item.array is None:return emitter.coerce(value, 'int', node)
    return emitter.at(f'class_array_{ord(item.array.code)}_pack(&({emitter.number(value)}))', node)


def statement(emitter, node):
    if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):return None
    if not emitter.model.is_module_plan(emitter.plan):return None
    data = prepare(emitter.model)
    if not data:return None
    item = data.get(emitter.model.resolved_name(emitter.plan, node.targets[0]))
    if item is None:return None
    setup, value = emitter.capture(emitter.expression(node.value))
    handle = '(' + value.code + ')' + ('.0' if item.array is not None else '')
    return setup + f'class_data_init_{item.index}(class_data_take({handle}));'


def reference(emitter, target):
    if not isinstance(target, ast.Subscript):return None
    item = selected(emitter, target.value)
    if item is None:return None
    before, index = emitter.capture(emitter.expression(target.slice))
    return before, ('module_data', item, index, emitter.kind(target))


def load(emitter, reference, node, kind=None):
    from .native_classes import Expression
    from .native_list_positions import project_element
    _, item, index, element = reference
    code = emitter.at(f'class_data_get_{item.index}(&({emitter.number(index)}))', node)
    return project_element(emitter, code, 'int', kind or element, node)


def store(emitter, reference, value, node):
    _, item, index, _ = reference
    before, captured = emitter.capture(value)
    stored = _store_value(emitter, item, captured, node)
    return '{' + before + emitter.at(f'class_data_set_{item.index}(&({emitter.number(index)}),{stored})', node) + ';}'


def read(emitter, node):
    from .native_classes import Expression
    if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
        indexed = reference(emitter, node)
        if indexed is None:return None
        before, place = indexed
        return Expression('{' + before + load(emitter, place, node).code + '}', emitter.kind(node))
    if not isinstance(node, ast.Call) or len(node.args) != 1 or node.keywords:return None
    if isinstance(node.func, ast.Attribute) and node.func.attr == 'append':
        item = selected(emitter, node.func.value)
        if item is None:return None
        before, value = emitter.capture(emitter.expression(node.args[0]))
        stored = _store_value(emitter, item, value, node)
        return Expression('{' + before + f'class_data_push_{item.index}({stored})' + '}', 'none')
    item = selected(emitter, node.args[0])
    if item is None or emitter.model.builtin_identity(emitter.plan, node.func, {}) != BuiltinIdentity('len'):return None
    return Expression(f'class_from_usize(class_data_len_{item.index}())', 'int')


def runtime(model):
    data = getattr(model, 'native_module_data', None)
    if not data:return ''
    pieces = ['''#[inline(always)]
fn class_data_offset(index:&NativeInt,length:usize)->Option<usize>{
    if let Ok(offset)=usize::try_from(*index){return if offset<length{Some(offset)}else{None};}
    let position=length as i128+*index as i128;
    if position<0{None}else{Some(position as usize)}
}
fn class_data_take<T:Clone>(values:Rc<RefCell<Vec<T>>>)->Vec<T>{
    Rc::try_unwrap(values).map(|cell|cell.into_inner()).unwrap_or_else(|shared|shared.borrow().clone())
}
struct ClassDataCell<T>(std::cell::UnsafeCell<Vec<T>>);
// SAFETY: generated programs never share module data across threads.
unsafe impl<T> Sync for ClassDataCell<T>{}''']
    for item in sorted(data.values(), key=lambda item: item.index):
        k, raw = item.index, item.raw
        noun = 'array' if item.array is not None else 'list'
        pieces.append(
            f'static CLASS_DATA_{k}:ClassDataCell<{raw}>=ClassDataCell(std::cell::UnsafeCell::new(Vec::new()));\n'
            # SAFETY (all helpers below): generated programs are single-threaded and
            # each reference is confined to one helper call, which runs no user code
            # and no other data helper.
            f'fn class_data_init_{k}(values:Vec<{raw}>){{unsafe{{*CLASS_DATA_{k}.0.get()=values}}}}\n'
            f'#[inline(always)]fn class_data_get_{k}(index:&NativeInt)->Result<NativeInt,String>{{let data=unsafe{{&*CLASS_DATA_{k}.0.get()}};'
            f'match class_data_offset(index,data.len()){{Some(offset)=>Ok(data[offset] as NativeInt),None=>Err("IndexError: {noun} index out of range".to_owned())}}}}\n'
            f'#[inline(always)]fn class_data_set_{k}(index:&NativeInt,value:{raw})->Result<(),String>{{let data=unsafe{{&mut *CLASS_DATA_{k}.0.get()}};'
            f'match class_data_offset(index,data.len()){{Some(offset)=>{{data[offset]=value;Ok(())}},None=>Err("IndexError: {noun} assignment index out of range".to_owned())}}}}\n'
            f'#[inline(always)]fn class_data_push_{k}(value:{raw}){{unsafe{{(*CLASS_DATA_{k}.0.get()).push(value)}}}}\n'
            f'#[inline(always)]fn class_data_len_{k}()->usize{{unsafe{{(*CLASS_DATA_{k}.0.get()).len()}}}}')
    return '\n'.join(pieces)
