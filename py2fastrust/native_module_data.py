"""Direct Vec storage for module containers whose identity cannot escape.

A late binding also needs an unbound state and proof that an indexed
operation cannot reenter Python between selecting the binding and using it.
"""
import ast
from dataclasses import dataclass
from itertools import groupby

from .native_class_layout_specialization import REFLECTION_ATTRIBUTES
from .native_types import ListType
from .references import BuiltinIdentity


@dataclass(frozen=True)
class Global:
    name: object
    index: int
    kind: object
    raw: str
    initializer: ast.Assign
    array: object = None
    late: bool = False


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


def _scalar_access(model, plan, node):
    from .native_classes import shape
    from .native_scalar_effects import scalar_rhs

    def kind(expression):
        cell = model.records.get((plan.index, id(expression)))
        return None if cell is None else shape(cell)

    def read(expression):
        return (isinstance(expression.value, ast.Name)
                and isinstance(kind(expression.value), ListType)
                and scalar_rhs(expression.slice, kind, read=read))

    return scalar_rhs(node, kind, read=read)


def _allows_late_bindings(unit):
    if getattr(unit, 'exec_units', ()) or len(getattr(unit, 'executable_source_units', (unit,))) != 1:
        return False
    namespace_access = REFLECTION_ATTRIBUTES | {'__import__', '__builtins__'}
    for node in ast.walk(unit.tree):
        if isinstance(node, ast.Name) and node.id in namespace_access:return False
        if isinstance(node, ast.Attribute) and node.attr in namespace_access:return False
        if isinstance(node, ast.alias) and (node.name in namespace_access or node.name == '__main__'):return False
        if isinstance(node, ast.ImportFrom) and node.module == '__main__':return False
    return True


def prepare(model):
    cached = getattr(model, 'native_module_data', None)
    if cached is not None:return cached
    model.native_module_data = {}
    unit = model.unit
    if unit is None or model.integer not in {'i64', 'i128'} or model.namespace.globals_observed:
        return model.native_module_data
    from .native_constant_divisors import prelude_length, _binding_name
    from .native_classes import shape
    from .native_arrays import ArrayType
    module = model.module
    fields = dict(model.namespace.fields())
    stores = {}
    for binding in unit.bindings:
        if binding.role not in {'load', 'parameter'}:
            stores.setdefault(binding.name, []).append(binding)
    prelude = {id(statement):i for i, statement in enumerate(unit.tree.body[:prelude_length(unit)])}
    late_allowed = _allows_late_bindings(unit)
    candidates = {}
    initializers = {}
    rejected = set()
    plans = [plan for plan in model.plans if plan.reachable]
    for plan in plans:
        for statement in _own_nodes(plan):
            if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                    and isinstance(statement.targets[0], ast.Name)):
                continue
            position = prelude.get(id(statement))
            late = position is None
            if late and not late_allowed:continue
            target = statement.targets[0]
            if not model.namespace.owns(plan, target):continue
            name = _binding_name(unit, target)
            found = stores.get(name, ())
            if len(found) != 1 or found[0].node != unit.ordinal(target):continue
            resolved = model.resolved_name(plan, target)
            kind = fields.get(resolved)
            if isinstance(kind, ListType) and kind.element == 'int':raw = 'NativeInt';array = None
            elif not late and isinstance(kind, ArrayType) and kind.element == 'int':raw = kind.raw;array = kind
            else:continue
            value = model.records.get((plan.index, id(statement.value)))
            if value is None:continue
            if shape(value) != kind:
                rejected.add(resolved);continue
            if late:
                expression = statement.value
                if not (isinstance(expression, (ast.List, ast.ListComp))
                        or (isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Mult)
                            and isinstance(expression.left, ast.List)
                            and _scalar_access(model, plan, expression.right))):
                    rejected.add(resolved);continue
            elif not _fresh(statement.value):
                continue
            candidates[resolved] = (statement, kind, raw, array, position)
            initializers[resolved] = plan
    if not candidates:return model.native_module_data
    names = {model.display_name(name) for name in candidates}
    unchecked = set()
    if late_allowed and any(position is None for _, _, _, _, position in candidates.values()):
        from .native_module_init_order import InitializationOrder
        order = InitializationOrder(unit, stores, _binding_name)
    else:
        order = None
    row_accesses = {}
    resizable = set()
    for plan in plans:
        parents = _parents(plan.node)
        for node in _own_nodes(plan):
            if not isinstance(node, ast.Name) or node.id not in names:continue
            if not model.namespace.owns(plan, node):continue
            resolved = model.resolved_name(plan, node)
            if resolved not in candidates or resolved in rejected:continue
            statement, _, _, _, position = candidates[resolved]
            if node is statement.targets[0]:continue
            if not isinstance(node.ctx, ast.Load):
                rejected.add(resolved);continue
            if position is not None and plan is module and _statement_index(unit.tree, node) <= position:
                rejected.add(resolved);continue
            parent = parents.get(id(node))
            grandparent = parents.get(id(parent))
            allowed = _use_allowed(model, plan, node, parent, grandparent, parents)
            if allowed and position is None:
                # The original list remains the target across index and
                # augmented-RHS evaluation even if its name is rebound.
                if isinstance(parent, ast.Subscript):
                    allowed = _scalar_access(model, plan, parent.slice)
                    if allowed and isinstance(grandparent, ast.AugAssign):
                        allowed = _scalar_access(model, plan, grandparent.value)
                elif isinstance(parent, ast.Attribute):
                    allowed = _scalar_access(model, plan, grandparent.args[0])
                    if allowed:
                        resizable.add(resolved)
                else:
                    allowed = isinstance(parent, ast.Call)
            if not allowed:
                rejected.add(resolved)
            elif position is None and order is not None:
                initializer = initializers[resolved]
                gate = order.gate(initializer, statement, model.lexical.scope(initializer))
                if order.proves(node, gate):
                    unchecked.add(id(node))
            if allowed and position is None and isinstance(parent, ast.Subscript):
                subscript = parent.slice
                if isinstance(subscript, ast.Name):
                    key = (plan.index, subscript.id)
                    row_accesses.setdefault(key, set()).add(resolved)
    for index, (resolved, (statement, kind, raw, array, position)) in enumerate(candidates.items()):
        if resolved in rejected:continue
        model.native_module_data[resolved] = Global(resolved, index, kind, raw, statement, array, position is None)
    model.native_module_data_groups = _packed_groups(model, plans, row_accesses.values(), resizable)
    model.native_module_data_unchecked = unchecked
    return model.native_module_data


def _packed_groups(model, plans, row_accesses, resizable):
    """Find consecutive, equally sized lists with related row accesses."""
    from .native_classes import shape

    items = {item.initializer:item for item in model.native_module_data.values()
             if item.late and item.name not in resizable}
    if len(items) < 2:return {}
    owners = {}
    for plan in plans:
        if isinstance(plan.node, (ast.Module, ast.FunctionDef)):
            owners.setdefault(plan.node, []).append(plan)

    def kind_at(plan, part):
        cell = model.records.get((plan.index, id(part)))
        return None if cell is None else shape(cell)

    def length_name(statement, variants):
        if statement not in items:return None
        value = statement.value
        if not (isinstance(value, ast.BinOp) and isinstance(value.op, ast.Mult)
                and isinstance(value.left, ast.List) and len(value.left.elts) == 1
                and isinstance(value.right, ast.Name)):
            return None
        default = value.left.elts[0]
        if not isinstance(default, ast.Constant) or type(default.value) is not int:return None
        if any(kind_at(plan, default) != 'int' or kind_at(plan, value.right) != 'int'
               for plan in variants):
            return None
        return value.right.id

    neighbors = {}
    for access in row_accesses:
        if len(access) > 1:
            for name in access:
                neighbors.setdefault(name, set()).update(access)

    def coaccessed(group):
        pending = {item.name for item in group}
        stack = [group[0].name]
        pending.remove(stack[0])
        while stack and pending:
            adjacent = pending.intersection(neighbors.get(stack.pop(), ()))
            pending.difference_update(adjacent)
            stack.extend(adjacent)
        return not pending

    layout = {}
    for owner, variants in owners.items():
        for length, statements in groupby(owner.body, key=lambda node:length_name(node, variants)):
            if length is None:continue
            group = tuple(items[node] for node in statements)
            if len(group) < 2 or any(item.initializer.targets[0].id == length for item in group):
                continue
            if coaccessed(group):
                for column, item in enumerate(group):
                    layout[item.index] = (group, column)
    return layout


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
    data = prepare(emitter.model)
    if not data:return None
    item = data.get(emitter.model.resolved_name(emitter.plan, node.targets[0]))
    if item is None or item.initializer is not node:return None
    packed = emitter.model.native_module_data_groups.get(item.index)
    if packed is not None:
        group, column = packed
        return '' if column else _packed_statement(emitter, group)
    return _initialize(emitter, item)


def _initialize(emitter, item):
    node = item.initializer
    setup, value = emitter.capture(emitter.expression(node.value))
    handle = '(' + value.code + ')' + ('.0' if item.array is not None else '')
    return setup + f'class_data_init_{item.index}(class_data_take({handle}));'


def _packed_statement(emitter, group):
    first = group[0]
    node = first.initializer.value
    size_setup, size = emitter.capture(emitter.expression(node.right))
    count = emitter.at(f'class_repetition_count(&({emitter.number(size)}))', node)
    values = ','.join(emitter.expression(item.initializer.value.left.elts[0]).code for item in group)
    # If the combined allocation cannot be reserved, retry the original
    # allocations in order so an exception exposes the original bindings.
    separate = ''.join(_initialize(emitter, item) for item in group)
    return (
        '{' + size_setup +
        f'if !class_data_pack_{first.index}({count},[{values}]){{{separate}}}' +
        '}'
    )


def _check_binding(emitter, item, node):
    if not item.late or id(node) in emitter.model.native_module_data_unchecked:return ''
    return emitter.at(f'class_data_bound_{item.index}()', node) + ';'


def reference(emitter, target):
    if not isinstance(target, ast.Subscript):return None
    item = selected(emitter, target.value)
    if item is None:return None
    before, index = emitter.capture(emitter.expression(target.slice))
    return _check_binding(emitter, item, target.value) + before, ('module_data', item, index, emitter.kind(target))


def load(emitter, reference, node, kind=None):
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
        binding = _check_binding(emitter, item, node.func.value)
        return Expression('{' + binding + before + f'class_data_push_{item.index}({stored})' + '}', 'none')
    item = selected(emitter, node.args[0])
    if item is None or emitter.model.builtin_identity(emitter.plan, node.func, {}) != BuiltinIdentity('len'):return None
    before = _check_binding(emitter, item, node.args[0])
    return Expression('{' + before + f'class_from_usize(class_data_len_{item.index}())' + '}', 'int')


def runtime(model):
    data = getattr(model, 'native_module_data', None)
    if not data:return ''
    pieces = ['''#[inline(always)]
fn class_data_offset(index:&NativeInt,length:usize)->Option<usize>{
    if NativeInt::BITS<=usize::BITS {
        // Vec's nonzero-size buffers cannot have more than isize::MAX items.
        let offset=*index as usize;
        if offset<length{return Some(offset);}
    } else if (*index as u128)<(length as u128) {
        return Some(*index as usize);
    }
    class_data_negative_offset(*index,length)
}
#[cold]
#[inline(never)]
fn class_data_negative_offset(index:NativeInt,length:usize)->Option<usize>{
    if index>=0{return None;}
    usize::try_from(length as i128+index as i128).ok()
}
fn class_data_take<T:Clone>(values:Rc<RefCell<Vec<T>>>)->Vec<T>{
    Rc::try_unwrap(values).map(|cell|cell.into_inner()).unwrap_or_else(|shared|shared.borrow().clone())
}
struct ClassDataCell<T>(std::cell::UnsafeCell<T>);
// SAFETY: generated programs never share module data across threads.
unsafe impl<T> Sync for ClassDataCell<T>{}''']
    if model.native_module_data_groups:
        pieces.append(_PACKED_VIEW_RUNTIME)
    for item in sorted(data.values(), key=lambda item: item.index):
        packed = model.native_module_data_groups.get(item.index)
        if packed is not None and packed[1] == 0:
            pieces.append(_packed_runtime(packed[0]))
        pieces.append(_storage_runtime(model, item, packed))
    return '\n'.join(pieces)


def _packed_runtime(group):
    first = group[0].index
    width = len(group)
    publish = ''.join(
        f'*CLASS_DATA_{item.index}.0.get()=Vec::new();'
        f'*CLASS_DATA_VIEW_{item.index}.0.get()=ClassPackedDataView'
        f'{{base:base.wrapping_add({column}),len:count,stride:{width}}};'
        f'*CLASS_DATA_BOUND_{item.index}.0.get()=true;'
        for column,item in enumerate(group)
    )
    return (
        f'static CLASS_DATA_PACK_{first}:ClassDataCell<Vec<[NativeInt;{width}]>>='
        f'ClassDataCell(std::cell::UnsafeCell::new(Vec::new()));\n'
        f'fn class_data_pack_{first}(count:usize,initial:[NativeInt;{width}])->bool{{'
        'let mut data=Vec::new();if data.try_reserve_exact(count).is_err(){return false;}'
        f'data.resize(count,initial);let base=data.as_mut_ptr().cast::<NativeInt>();'
        f'unsafe{{*CLASS_DATA_PACK_{first}.0.get()=data;{publish}}}true}}'
    )


_PACKED_VIEW_RUNTIME = """#[derive(Clone,Copy)]
struct ClassPackedDataView{base:*mut NativeInt,len:usize,stride:usize}
impl ClassPackedDataView {
    const EMPTY:Self=Self{base:std::ptr::null_mut(),len:0,stride:1};
    #[inline(always)]
    fn slot(self,index:&NativeInt)->Option<*mut NativeInt>{
        let offset=class_data_offset(index,self.len)?;
        // Packed and separate allocations cover every index of each fixed-length column.
        Some(unsafe{self.base.add(offset*self.stride)})
    }
}"""


def _packed_storage_runtime(model,item,group,column):
    from .native_classes import _string

    index=item.index
    view=f'*CLASS_DATA_VIEW_{index}.0.get()'
    storage=f'*CLASS_DATA_{index}.0.get()'
    clear=(f'*CLASS_DATA_PACK_{group[0].index}.0.get()=Vec::new();'
           if column==len(group)-1 else '')
    message=_string(f"NameError: name '{model.display_name(item.name)}' is not defined")
    return (
        f'static CLASS_DATA_VIEW_{index}:ClassDataCell<ClassPackedDataView>='
        f'ClassDataCell(std::cell::UnsafeCell::new(ClassPackedDataView::EMPTY));\n'
        f'static CLASS_DATA_BOUND_{index}:ClassDataCell<bool>=ClassDataCell(std::cell::UnsafeCell::new(false));\n'
        f'static CLASS_DATA_{index}:ClassDataCell<Vec<NativeInt>>=ClassDataCell(std::cell::UnsafeCell::new(Vec::new()));\n'
        f'#[inline(always)]fn class_data_bound_{index}()->Result<(),String>{{'
        f'if unsafe{{*CLASS_DATA_BOUND_{index}.0.get()}}{{Ok(())}}else{{Err({message}.to_owned())}}}}\n'
        f'fn class_data_init_{index}(mut values:Vec<NativeInt>){{'
        f'let current=ClassPackedDataView{{base:values.as_mut_ptr(),len:values.len(),stride:1}};'
        f'unsafe{{{storage}=values;{view}=current;*CLASS_DATA_BOUND_{index}.0.get()=true;{clear}}}}}\n'
        f'#[inline(always)]fn class_data_get_{index}(index:&NativeInt)->Result<NativeInt,String>{{'
        f'unsafe{{({view}).slot(index).map(|slot|*slot)}}.ok_or_else(||"IndexError: list index out of range".to_owned())}}\n'
        f'#[inline(always)]fn class_data_set_{index}(index:&NativeInt,value:NativeInt)->Result<(),String>{{'
        f'unsafe{{({view}).slot(index).map(|slot|*slot=value)}}.ok_or_else(||"IndexError: list assignment index out of range".to_owned())}}\n'
        f'#[inline(always)]fn class_data_len_{index}()->usize{{unsafe{{({view}).len}}}}'
    )


def _storage_runtime(model, item, packed):
    from .native_classes import _string

    if packed is not None:
        return _packed_storage_runtime(model,item,*packed)
    k, raw = item.index, item.raw
    noun = 'array' if item.array is not None else 'list'
    bound = initialize = ''
    # Late bindings retain the Python distinction between unbound and empty.
    if item.late:
        message = _string(f"NameError: name '{model.display_name(item.name)}' is not defined")
        bound = (
            f'static CLASS_DATA_BOUND_{k}:ClassDataCell<u8>=ClassDataCell(std::cell::UnsafeCell::new(0));\n'
            f'#[inline(always)]fn class_data_bound_{k}()->Result<(),String>{{'
            f'if unsafe{{*CLASS_DATA_BOUND_{k}.0.get()!=0}}{{Ok(())}}else{{Err({message}.to_owned())}}}}\n')
        initialize = f';*CLASS_DATA_BOUND_{k}.0.get()=1'
    # Each reference is confined to one helper call, with no user code or
    # other helper holding a reference to the storage during that call.
    return (
        bound + f'static CLASS_DATA_{k}:ClassDataCell<Vec<{raw}>>=ClassDataCell(std::cell::UnsafeCell::new(Vec::new()));\n'
        f'fn class_data_init_{k}(values:Vec<{raw}>){{unsafe{{*CLASS_DATA_{k}.0.get()=values{initialize}}}}}\n'
        f'#[inline(always)]fn class_data_get_{k}(index:&NativeInt)->Result<NativeInt,String>{{'
        f'let data=unsafe{{&*CLASS_DATA_{k}.0.get()}};'
        f'match class_data_offset(index,data.len()){{Some(offset)=>Ok(data[offset] as NativeInt),None=>Err("IndexError: {noun} index out of range".to_owned())}}}}\n'
        f'#[inline(always)]fn class_data_set_{k}(index:&NativeInt,value:{raw})->Result<(),String>{{'
        f'let data=unsafe{{&mut *CLASS_DATA_{k}.0.get()}};'
        f'match class_data_offset(index,data.len()){{Some(offset)=>{{data[offset]=value;Ok(())}},None=>Err("IndexError: {noun} assignment index out of range".to_owned())}}}}\n'
        f'#[inline(always)]fn class_data_push_{k}(value:{raw}){{unsafe{{(*CLASS_DATA_{k}.0.get()).push(value)}}}}\n'
        f'#[inline(always)]fn class_data_len_{k}()->usize{{unsafe{{(*CLASS_DATA_{k}.0.get()).len()}}}}'
    )
