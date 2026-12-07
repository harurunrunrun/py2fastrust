"""Indexing and len() of a bytes instance field without copying the field.

A field getter returns an owned value, which for bytes copies the whole
buffer; ``self.buffer[self.position]`` in a parsing loop would copy it once per
byte. These reads instead pass the borrowed field to a closure. The receiver
is evaluated first and the field's presence is checked before the index, as in
Python. The index is restricted to expressions that read locals, constants and
instance fields, which neither run user code nor mutably borrow an object, so
evaluating it while the field is borrowed observes the same values.
"""
import ast


def field(emitter, node):
    """(owner, index) of a bytes field read by this attribute expression."""
    from .native_classes import domain, shape
    if not isinstance(node, ast.Attribute) or not isinstance(node.ctx, ast.Load):return None
    try:receiver = emitter.kind(node.value);kind = emitter.kind(node)
    except Exception:return None
    if kind != 'bytes' or domain(receiver) != 'object':return None
    owner = emitter.model.classes.get(getattr(receiver, 'name', None))
    if owner is None:return None
    name = emitter.model.resolved_name(emitter.plan, node)
    if name not in owner.fields:return None
    index = list(owner.fields).index(name)
    from .native_owned_class_lists import selected as owned_field_selected
    if owned_field_selected(emitter.model, owner, index):return None
    if shape(list(owner.fields.values())[index].cell) != 'bytes':return None
    return owner, index


def _pure(emitter, node):
    if isinstance(node, ast.Constant):return type(node.value) in (int, bool)
    if isinstance(node, ast.Name):return True
    if isinstance(node, ast.Attribute):
        from .native_classes import domain
        if not isinstance(node.value, ast.Name):return False
        try:receiver = emitter.kind(node.value);kind = emitter.kind(node)
        except Exception:return False
        if domain(receiver) != 'object' or kind not in {'int', 'bool'}:return False
        owner = emitter.model.classes.get(getattr(receiver, 'name', None))
        return owner is not None and emitter.model.resolved_name(emitter.plan, node) in owner.fields
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        return _pure(emitter, node.left) and _pure(emitter, node.right)
    return False


def subscript(emitter, node, wanted):
    from .native_classes import Expression
    if not isinstance(node, ast.Subscript) or isinstance(node.slice, ast.Slice):return None
    found = field(emitter, node.value)
    if found is None or not _pure(emitter, node.slice):return None
    try:
        if emitter.kind(node.slice) not in {'int', 'bool'}:return None
    except Exception:return None
    owner, index = found
    before, receiver = emitter.capture(emitter.expression(node.value.value))
    position = emitter.number(emitter.expression(node.slice))
    offset = emitter.at(f'class_index(&({position}),bytes.len()).map_err(|error|class_index_error(error,"IndexError: index out of range"))', node)
    body = f'|bytes:&[u8]|->ClassResult<NativeInt>{{Ok(class_from_usize(bytes[{offset}] as usize))}}'
    view = emitter.at(f'class_view_{owner.index}_{index}(&({receiver.code}),{body})', node.value) + '?'
    raw = Expression('{' + before + view + '}', 'int')
    return Expression(emitter.coerce(raw, wanted, node), wanted)


def length(emitter, node):
    from .native_classes import Expression
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or len(node.args) != 1 or node.keywords:return None
    from .native_physical_list_builtins import static_builtin
    if not static_builtin(emitter.model, emitter.plan, node.func, 'len'):return None
    found = field(emitter, node.args[0])
    if found is None:return None
    owner, index = found
    before, receiver = emitter.capture(emitter.expression(node.args[0].value))
    view = emitter.at(f'class_view_{owner.index}_{index}(&({receiver.code}),|bytes:&[u8]|bytes.len())', node.args[0])
    raw = Expression('{' + before + 'class_from_usize(' + view + ')}', 'int')
    wanted = emitter.kind(node)
    return Expression(emitter.coerce(raw, wanted, node), wanted)


def getter(owner, i, argument, receiver, getter_body):
    """The borrowing view function generated next to a bytes field getter."""
    plain = f'Ok(({receiver}).borrow().field_{i}.clone())'
    optional = f'({receiver}).borrow().field_{i}.clone().ok_or_else('
    if getter_body == plain:
        body = f'Ok(f(&({receiver}).borrow().field_{i}))'
    elif getter_body.startswith(optional):
        body = f'({receiver}).borrow().field_{i}.as_ref().map(|value|f(value)).ok_or_else(' + getter_body[len(optional):]
    else:
        body = f'class_get_{owner.index}_{i}(value).map(|value|f(&value))'
    return f'fn class_view_{owner.index}_{i}<R>(value:{argument},f:impl FnOnce(&[u8])->R)->Result<R,String>{{{body}}}'
