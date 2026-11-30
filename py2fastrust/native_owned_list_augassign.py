"""Fused ``obj.field[i] op= scalar`` for integer lists stored inside an object.

The ordinary lowering reads the element through one object borrow and writes
it back through another, normalizing the index twice. When the right operand
is a closed scalar expression (locals, constants and arithmetic on them), no
Python code can run between the load and the store, so one mutable borrow of
the object can cover the whole update. Python's order is kept: the target
object and index are evaluated first, the element load can fail with the
read-side IndexError, then the right operand and the operator run.
"""
import ast


def emit(emitter, node, setup, reference, old_kind):
    if reference[0] != 'owned_class_index' or old_kind != 'int':
        return None
    _, info, owner, index = reference
    if index is None or info.kind.element != 'int' or emitter.kind(node.target) != 'int':
        return None
    from .native_class_record_fields import selected as record
    from .native_owned_object_places import selected as owned_object
    model = emitter.model
    if record(model, info) is not None or owned_object(model, info.owner):
        return None
    from .native_scalar_effects import scalar_rhs
    if emitter.kind(node.value) != 'int' or not scalar_rhs(node.value, emitter.kind):
        return None
    from .native_classes import Expression
    from .native_initialized_owned_fields import selected as initialized
    field = f'field_{info.index}'
    values = (f'&mut {{}}.{field}' if initialized(model, info.owner, info.index)
              else f'{{}}.{field}.as_mut().expect("checked stable field")')
    guard, offset, slot = emitter.fresh(), emitter.fresh(), emitter.fresh()
    vector = values.format(guard)
    length = emitter.fresh()
    lookup = emitter.at(f'{{let {length}=({vector}).len();class_normalize_index(&({emitter.number(index)}),{length})'
                        f'.filter(|offset|*offset<{length})'
                        '.ok_or_else(||"IndexError: list index out of range".to_owned())}', node.target)
    more, right = emitter.capture(emitter.expression(node.value))
    result = emitter.numeric.binary(node.op, Expression(f'{slot}.clone()', 'int'), right, node)
    if getattr(result, 'kind', None) != 'int':
        return None
    code = result.code
    return ('{' + setup + f'let mut {guard}={owner.code}.borrow_mut();let {offset}={lookup};'
            + f'let {slot}=&mut ({vector})[{offset}];' + more + f'*{slot}={code};' + '}')
