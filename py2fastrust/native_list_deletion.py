"""``del list[index]`` and ``del list[slice]`` following Objects/listobject.c (3.14).

The receiver is evaluated first, then the index or slice bounds. An item
index is normalized once against the current length and reports
``IndexError: list assignment index out of range`` outside it. A slice uses
the same index adjustment as slice reads; a step of 1 removes one contiguous
run, other steps remove every selected position, and a zero step raises
``ValueError`` before any element is removed. Single-typecode ``array.array``
buffers share these rules with ``array assignment index out of range``.
"""
import ast

INTEGRAL = frozenset({'int', 'bool', 'int_bool'})
SEALED_INDEX = INTEGRAL | {
    'none', 'float', 'complex', 'str', 'bytes', 'bytearray', 'array', 'list',
    'tuple', 'tuple_sequence', 'range', 'dict', 'set', 'deque',
}


def _buffer_kind(kind):
    from .native_arrays import ArrayType
    # bytearray shares the Rc<RefCell<Vec<u8>>> buffer layout (bytearray_ass_subscript with NULL).
    return isinstance(kind, ArrayType) or getattr(kind, '_native_bytearray', False)


def item_storage(kind):
    from .native_classes import domain
    return domain(kind) == 'list' or _buffer_kind(kind)


def check_item_index(value, node):
    from .native_classes import ClassUnsupported, domain, shape
    from .native_types import EmptyType, alternatives

    for kind in alternatives(shape(value)):
        if kind is not None and not isinstance(kind, EmptyType) and domain(kind) not in SEALED_INDEX:
            raise ClassUnsupported(node, 'this indexed deletion needs the key\'s __index__ conversion protocol',
                                   types=(('index', kind),), proof='sequence deletion index conversion')


def invalidate_positions(model, owner):
    from .native_union_sequences import branches
    from .native_list_positions import invalidate

    for choice in branches(owner):
        if choice.tag == 'list':
            invalidate(model, choice)


def requires_frames(unit, analysis):
    from .native_types import ListType, alternatives
    for node in ast.walk(unit.tree):
        if not isinstance(node, ast.Delete):
            continue
        for target in node.targets:
            for child in ast.walk(target):
                if isinstance(child, ast.Subscript) and any(
                        isinstance(part, ListType)
                        for facts in analysis.scopes.values()
                        for part in alternatives(facts.expressions.get(unit.ordinal(child.value)))):
                    return True
    return False


def analyze(model, plan, target, environment):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives
    if not isinstance(target, ast.Subscript):
        return False
    owner = model.expression(plan, target.value, environment)
    if shape(owner) is None and not model.final:
        # Not resolved yet: a later analysis pass decides this deletion.
        return True
    if not item_storage(shape(owner)):
        return False
    slicing = isinstance(target.slice, ast.Slice)
    parts = (target.slice.lower, target.slice.upper, target.slice.step) if slicing else (target.slice,)
    for part in parts:
        if part is None:
            continue
        value = model.expression(plan, part, environment)
        allowed = INTEGRAL | {'none'} if slicing else INTEGRAL
        if any(kind is not None and kind not in allowed for kind in alternatives(shape(value))):
            raise ClassUnsupported(part, 'this list deletion index needs its __index__ conversion or TypeError protocol; builtin integer indices and slice bounds are implemented',
                                   types=(('index', shape(value)),), proof='list deletion index conversion')
    invalidate_positions(model, owner)
    sites = getattr(model, 'list_deletion_sites', None)
    if sites is None:
        sites = model.list_deletion_sites = set()
    sites.add((plan.index, id(target)))
    return True


def emit(emitter, target):
    if (emitter.plan.index, id(target)) not in getattr(emitter.model, 'list_deletion_sites', ()):
        return None
    before, owner = emitter.capture(emitter.expression(target.value))
    if isinstance(target.slice, ast.Slice):
        from .native_frame_slices import convert_bounds
        emitter.model.native_list_deletion_required = True
        storage = '&' + owner.code + ('.0' if _buffer_kind(owner.kind) else '')
        bounds = []
        for part in (target.slice.lower, target.slice.upper, target.slice.step):
            if part is None:
                bounds.append(None)
                continue
            setup, value = emitter.capture(emitter.expression(part))
            before += setup
            bounds.append(value)
        setup, names = convert_bounds(emitter, target, bounds)
        emitter.model.native_frame_slices_required = True
        if getattr(owner.kind, '_native_bytearray', False) and getattr(emitter.model, 'native_memoryview_required', False):
            call = f'class_bytearray_slice_assign(&{owner.code},' + ','.join(names) + ',Vec::new())'
        else:
            call = 'class_list_delete_slice(' + storage + ',' + ','.join(names) + ')'
        return '{' + before + setup + emitter.at(call, target) + ';}'
    setup, index = emitter.capture(emitter.expression(target.slice))
    return '{' + before + setup + emit_item(emitter, target, owner, index) + ';}'


def emit_item(emitter, target, owner, index):
    from .native import _string
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_types import EmptyType
    from .native_unions import project

    buffer = _buffer_kind(owner.kind)
    bytearray = getattr(owner.kind, '_native_bytearray', False)
    storage = '&(' + owner.code + ')' + ('.0' if buffer else '')
    name = 'bytearray' if bytearray else 'array' if buffer else 'list'
    suffix = ' index out of range' if bytearray else ' assignment index out of range'
    message = _string('IndexError: ' + name + suffix)

    def branch(kind, code):
        if isinstance(kind, EmptyType):
            return 'native_empty::<()>(' + code + ')'
        value = Expression(code, kind)
        if kind not in INTEGRAL:
            if name == 'array':
                error = '"TypeError: array indices must be integers".to_owned()'
            else:
                template = _string('TypeError: ' + name + ' indices must be integers or slices, not {}')
                error = 'format!(' + template + ',' + _type_name(emitter, value, target) + ')'
            return emitter.at('Err::<(),String>(' + error + ')', target)
        emitter.model.native_list_deletion_required = True
        number = emitter.number(value)
        wide = '(' + number + ').to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
        if bytearray and getattr(emitter.model, 'native_memoryview_required', False):
            call = f'class_bytearray_delete_exported_item(&{owner.code},{wide})'
        else:
            call = 'class_list_delete_item(' + storage + ',' + wide + ',' + message + ')'
        return emitter.at(call, target)

    return project(index.kind, index.code, branch)


RUNTIME = r'''
fn class_list_delete_item<T>(owner:&RefCell<Vec<T>>,index:Option<i128>,message:&str)->Result<(),String>{
 let index=index.filter(|index|isize::try_from(*index).is_ok()).ok_or_else(||"IndexError: cannot fit 'int' into an index-sized integer".to_owned())?;
 let removed={
  let mut target=owner.borrow_mut();let length=target.len() as i128;
  let position=if index<0{index+length}else{index};
  if position<0||position>=length{return Err(message.to_owned());}
  target.remove(position as usize)
 };
 drop(removed);Ok(())
}
'''

# Slice deletion uses native_slice_indices, present only with frame slices.
SLICE_RUNTIME = r'''
fn class_list_delete_slice<T>(owner:&RefCell<Vec<T>>,start:Option<i128>,stop:Option<i128>,step:Option<i128>)->Result<(),String>{
 let removed:Vec<T>={
  let mut target=owner.borrow_mut();
  let indices=native_slice_indices(target.len(),start,stop,step)?;
  if indices.len()==0{Vec::new()}
  else if step.unwrap_or(1)==1{
   let begin=usize::try_from(indices.cursor).expect("bounded forward slice");
   target.drain(begin..begin+indices.len()).collect()
  }else{
   let mut keep=vec![true;target.len()];
   for index in indices{keep[index]=false;}
   let mut position=0;let mut removed=Vec::new();
   let mut kept=Vec::with_capacity(target.len());
   for value in target.drain(..){if keep[position]{kept.push(value);}else{removed.push(value);}position+=1;}
   *target=kept;removed
  }
 };
 drop(removed);Ok(())
}
'''


def runtime(model):
    if not getattr(model, 'native_list_deletion_required', False):return ''
    return RUNTIME + (SLICE_RUNTIME if getattr(model, 'native_frame_slices_required', False) else '')
