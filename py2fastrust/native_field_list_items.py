"""Index a list held in a plain instance field without cloning its handle.

``obj.field[i]`` normally reads the field (cloning the list's ``Rc``) and then
indexes the clone. For a plain ``Rc<RefCell<..>>`` instance whose field holds
an ordinary list, one helper borrows the instance and the list just for the
element access. The index must be a simple expression of names and constants,
so evaluating it before the attribute lookup has no observable effect beyond
the order of error messages.
"""
import ast

from .native_types import ListType


def _simple(node):
    if isinstance(node, (ast.Name, ast.Constant)):return True
    if isinstance(node, ast.UnaryOp):return _simple(node.operand)
    if isinstance(node, ast.BinOp):return _simple(node.left) and _simple(node.right)
    return False


def plain(model, owner, index):
    """Whether field ``index`` of ``owner`` is an Option/initialized list in a RefCell object."""
    from .native_copy_scalar_fields import selected as copied
    from .native_owned_object_places import selected as owned_object
    from .native_value_classes import selected as unboxed
    from .native_packed_value_fields import selected as packed
    from .native_scalar_constructor_data import selected as stack_constructor
    from .native_owned_class_lists import selected as owned_field
    from .native_constant_field_projection import selected as constant_field
    if (copied(model, owner) or owned_object(model, owner) or unboxed(model, owner) or packed(model, owner)
            or stack_constructor(model, owner) or owned_field(model, owner, index) or constant_field(model, owner, index)):
        return False
    from .native_classes import shape, domain
    kind = shape(list(owner.fields.values())[index].cell)
    return isinstance(kind, ListType) and domain(kind) == 'list'


def reference(emitter, target):
    if getattr(emitter, 'augmented_target', None) is target:return None
    if not (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Attribute)
            and not isinstance(target.slice, ast.Slice) and _simple(target.slice)):
        return None
    from .native_classes import InstanceType, shape
    receiver = target.value.value
    kind = emitter.kind(receiver)
    if not isinstance(kind, InstanceType):return None
    owner = emitter.model.classes.get(kind.name)
    name = emitter.model.resolved_name(emitter.plan, target.value)
    if owner is None or name not in owner.fields:return None
    from .native_finite_attributes import selected
    if selected(emitter.model, emitter.plan, target.value):return None
    position = list(owner.fields).index(name)
    if not plain(emitter.model, owner, position):return None
    field = shape(owner.fields[name].cell)
    if emitter.kind(target.value) != field:return None
    setup, value = emitter.capture(emitter.expression(receiver))
    if not isinstance(value.kind, InstanceType) or value.kind.name != kind.name:return None
    more, index = emitter.capture(emitter.expression(target.slice))
    if index.kind not in {'int', 'bool'}:
        # Other index kinds keep the general attribute-then-index path.
        return None
    used = emitter.model.__dict__.setdefault('field_list_items', set())
    used.add((owner.index, position))
    return setup + more, ('field_index', value, owner, position, index, field)


def load(emitter, reference, node, kind=None):
    from .native_list_positions import project_element
    _, value, owner, position, index, field = reference
    raw = emitter.at(f'class_item_{owner.index}_{position}(&({value.code}),&({emitter.number(index)}))', node)
    return project_element(emitter, raw, field.element, kind or field.element, node)


def store(emitter, reference, value, node):
    _, receiver, owner, position, index, field = reference
    before, captured = emitter.capture(value)
    stored = emitter.coerce(captured, field.element, node)
    call = f'class_set_item_{owner.index}_{position}(&({receiver.code}),&({emitter.number(index)}),{stored})'
    return '{' + before + emitter.at(call, node) + ';}'


def runtime(model, emitter):
    from .native_classes import shape, _string
    from .native_initialized_owned_fields import selected as initialized
    pieces = []
    for owner in model.classes.values():
        for position, value in enumerate(owner.fields.values()):
            if (owner.index, position) not in getattr(model, 'field_list_items', ()):continue
            element = emitter.rust_type(shape(value.cell).element)
            message = _string(f"AttributeError: '{owner.node.name}' object has no attribute '{value.name}'")
            if initialized(model, owner, position):
                access = f'let list=&object.field_{position};'
            else:
                access = f'let list=object.field_{position}.as_ref().ok_or_else(||{message}.to_owned())?;'
            handle = f'&ClassHandle_{owner.index}'
            pieces.append(f'#[inline(always)]fn class_item_{owner.index}_{position}(value:{handle},index:&NativeInt)->Result<{element},String>'
                          f'{{let object=value.borrow();{access}class_list_get(list,index)}}')
            pieces.append(f'#[inline(always)]fn class_set_item_{owner.index}_{position}(value:{handle},index:&NativeInt,item:{element})->Result<(),String>'
                          f'{{let object=value.borrow();{access}class_list_set(list,index,item)}}')
    return '\n'.join(pieces)
