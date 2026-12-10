"""Typed writes to contiguous and extended array.array slices."""
import ast

from .native_types import EmptyType, alternatives


def _sites(model):
    return model.__dict__.setdefault('native_array_slice_writes', set())


def analyze(model, plan, node, owner, environment, *, index=None, bounds=None):
    from .native_arrays import array_kind
    from .native_classes import ClassUnsupported, domain, shape
    from .native_frame_slices import INTEGRAL, INVALID_BOUNDS
    from .native_slice_objects import SLICE

    if not array_kind(shape(owner)):
        return False
    if bounds is None:
        if isinstance(node.slice, ast.Slice):
            bounds = [None if child is None else model.expression(plan, child, environment)
                      for child in (node.slice.lower, node.slice.upper, node.slice.step)]
        elif index is not None and shape(index) == SLICE:
            bounds = ()
        else:
            return False
    for bound in bounds:
        if bound is None:
            continue
        for kind in alternatives(shape(bound)):
            if (kind is None and not model.final) or isinstance(kind, EmptyType):
                continue
            if domain(kind) not in INTEGRAL | {'none'} | INVALID_BOUNDS:
                raise ClassUnsupported(node.slice, 'array slice assignment bound needs an unsupported custom __index__ conversion',
                                       types=(('bound', kind),), proof='builtin array slice-index conversion')
    _sites(model).add((plan.index, id(node)))
    model.native_frame_slices_required = True
    return True


def captured_store(model, plan, node, environment):
    from .native_list_slice_assignment import captured_read

    site = captured_read(model, plan, node)
    return site is not None and analyze(model, plan, node, site.owner, environment, bounds=site.bounds)


def reference(emitter, node):
    if (emitter.plan.index, id(node)) not in _sites(emitter.model):
        return None
    from .native_frame_slices import capture_bounds

    setup, owner = emitter.capture(emitter.expression(node.value))
    before, bounds = capture_bounds(emitter, node)
    return setup + before, ('array_slice', owner, bounds)


def store(emitter, reference, value, node):
    from .native import _string
    from .native_arrays import ArrayType
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_frame_slices import convert_bounds
    from .native_unions import project

    _, owner, bounds = reference
    setup, names = convert_bounds(emitter, node, bounds)

    def for_target(target_kind, target_code):
        def for_source(source_kind, source_code):
            if target_kind == source_kind:
                emitter.model.native_array_slice_write_required = True
                return 'class_array_slice_write(&' + target_code + '.0,&' + source_code + '.0,' + ','.join(names) + ')'
            if isinstance(source_kind, ArrayType):
                error = _string('TypeError: bad argument type for built-in operation') + '.to_owned()'
            else:
                template = _string('TypeError: can only assign array (not "{}") to array slice')
                error = 'format!(' + template + ',' + _type_name(emitter, Expression(source_code, source_kind), node) + ')'
            return 'Err::<(),String>(' + error + ')'
        return project(value.kind, value.code, for_source)

    return setup + emitter.at(project(owner.kind, owner.code, for_target), node) + ';'


RUNTIME = r'''
fn class_array_slice_write<T: Copy>(
    target: &Rc<RefCell<Vec<T>>>, source: &Rc<RefCell<Vec<T>>>,
    start: Option<i128>, stop: Option<i128>, step: Option<i128>,
) -> Result<(), String> {
    let size = target.borrow().len();
    let indices = native_slice_indices(size, start, stop, step)?;
    let selected = indices.len();
    let inserted = source.borrow().len();
    let contiguous = step.unwrap_or(1) == 1;
    if !contiguous && inserted != 0 && inserted != selected {
        return Err(format!("ValueError: attempt to assign array of size {} to extended slice of size {}", inserted, selected));
    }
    if Rc::ptr_eq(target, source) {
        if contiguous && selected == size {
            return Ok(());
        }
        let mut snapshot = Vec::new();
        snapshot.try_reserve(inserted).map_err(|_| "MemoryError".to_owned())?;
        snapshot.extend_from_slice(&source.borrow());
        class_array_write_slice(&mut target.borrow_mut(), indices, contiguous, &snapshot)
    } else {
        class_array_write_slice(&mut target.borrow_mut(), indices, contiguous, &source.borrow())
    }
}

fn class_array_write_slice<T: Copy>(
    target: &mut Vec<T>, indices: NativeSlice, contiguous: bool, source: &[T],
) -> Result<(), String> {
    let selected = indices.len();
    if contiguous {
        let start = indices.cursor as usize;
        let end = start + selected;
        let old_len = target.len();
        if source.len() > selected {
            let extra = source.len() - selected;
            target.try_reserve(extra).map_err(|_| "MemoryError".to_owned())?;
            target.extend_from_slice(&source[..extra]);
        }
        if source.len() != selected {
            target.copy_within(end..old_len, start + source.len());
            target.truncate(old_len - selected + source.len());
        }
        target[start..start + source.len()].copy_from_slice(source);
    } else if source.is_empty() {
        if selected != 0 {
            let step = indices.step.abs();
            let mut next = if indices.step < 0 {
                indices.cursor + (selected as i128 - 1) * indices.step
            } else {
                indices.cursor
            };
            let mut index = 0_i128;
            let mut remaining = selected;
            target.retain(|_| {
                let keep = index != next;
                if !keep {
                    remaining -= 1;
                    if remaining != 0 {
                        next += step;
                    }
                }
                index += 1;
                keep
            });
        }
    } else {
        for (index, item) in indices.zip(source) {
            target[index] = *item;
        }
    }
    Ok(())
}
'''
