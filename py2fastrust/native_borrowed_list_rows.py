"""Read nested list items through borrowed rows instead of cloned row handles.

``a[i][j]`` (and deeper chains) over typed lists normally clones the row
handle ``a[i]`` before indexing it. When every index is a pure integer
expression (names, integer constants, integer arithmetic and such reads of
other lists), no Python code runs between the owner read and the item read,
so each row can stay borrowed for that span. ``len(a[i])`` borrows the same
rows instead of cloning the measured row.

A row may also be a finite union of one list type and scalars (``int``,
``float``, ``bool``); a scalar row raises the same ``TypeError`` as before.

The evaluation order is unchanged: owner, first index, first bound check,
next index, then the next row's type check and bound check, and so on.
Only shared borrows are taken while indexes run, the same borrows the cloned
reads take; pure indexes write no list.

``a[i][j] = value`` (with ``value`` already evaluated) borrows the parent rows
the same way, evaluates the last index, then borrows only the stored row
mutably for the store itself. Typed lists are finite types, so the stored
row can never be one of its own parents.
"""
import ast

from .native_types import ListType, UnionType, union_variant


_INTEGER_OPERATORS = (ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Mod, ast.LShift, ast.RShift,
                      ast.BitAnd, ast.BitOr, ast.BitXor)
_SCALARS = {'int': 'int', 'float': 'float', 'bool': 'bool'}


def _kind(emitter, node):
    try:
        return emitter.kind(node)
    except Exception:
        return None


def _row(kind):
    """The list type a row of ``kind`` holds, or None."""
    if type(kind) is ListType:
        return kind
    if type(kind) is UnionType:
        lists = [choice for choice in kind.alternatives if type(choice) is ListType]
        others = [choice for choice in kind.alternatives if type(choice) is not ListType]
        if len(lists) == 1 and all(isinstance(choice, str) and choice in _SCALARS for choice in others):
            return lists[0]
    return None


def _pure(emitter, node):
    """Integer expression that runs no Python code and writes nothing."""
    if _kind(emitter, node) != 'int':
        return False
    if isinstance(node, ast.Constant):
        return type(node.value) is int
    if isinstance(node, ast.Name):
        return isinstance(node.ctx, ast.Load)
    if isinstance(node, ast.UnaryOp):
        return isinstance(node.op, (ast.USub, ast.UAdd, ast.Invert)) and _pure(emitter, node.operand)
    if isinstance(node, ast.BinOp):
        return (isinstance(node.op, _INTEGER_OPERATORS)
                and _pure(emitter, node.left) and _pure(emitter, node.right))
    if isinstance(node, ast.Subscript):
        return _levels(emitter, node) is not None
    return False


def _levels(emitter, node):
    """(owner, levels) of a pure load chain ``owner[i1]...[in]`` over lists.

    ``levels`` are the subscript nodes from the innermost outward; each one
    indexes a typed list row (see ``_row``) with a pure index.
    """
    levels = []
    current = node
    while isinstance(current, ast.Subscript):
        if not isinstance(current.ctx, ast.Load) or isinstance(current.slice, ast.Slice):
            return None
        levels.append(current)
        current = current.value
    if not isinstance(current, ast.Name) or not isinstance(current.ctx, ast.Load):
        return None
    from .native_row_field_families import local_family
    if local_family(emitter, emitter.model.resolved_name(emitter.plan, current)) is not None:
        return None
    levels.reverse()
    if type(_kind(emitter, current)) is not ListType:
        return None
    for level in levels:
        if _row(_kind(emitter, level.value)) is None or not _pure(emitter, level.slice):
            return None
    return current, levels


def _owner(emitter, owner):
    """Setup binding the owner's list handle (by reference when possible).

    Returns (setup, handle, physical): a physical owner is a function-local
    ``Vec`` place, which needs no ``RefCell`` borrow.
    """
    from .native_owned_local_lists import selected, checked
    handle = emitter.fresh()
    local = selected(emitter, owner)
    if local is not None:
        return f'let {handle}={checked(emitter, local, owner)};', handle, True
    loaded = emitter.expression(owner)
    borrowed = emitter.readonly_list_place(owner, loaded)
    if borrowed is not None:
        return f'let {handle}=&{borrowed};', handle, False
    name = emitter.model.resolved_name(emitter.plan, owner)
    slot = emitter.slots.get((name, loaded.kind))
    prefix = f'native_at({slot}.clone().ok_or_else('
    if slot is not None and loaded.code.startswith(prefix):
        # Borrow the local slot instead of cloning the handle; the pure
        # indexes cannot rebind it.
        code = 'native_at(' + slot + '.as_ref().ok_or_else(' + loaded.code[len(prefix):]
        return f'let {handle}={code};', handle, False
    return f'let {handle}=&({loaded.code});', handle, False


def _unguarded(place, verb):
    """A shared read of a list cell without writing its borrow count.

    Only pure index arithmetic and element clones run while such a read is
    live, so no mutable borrow can start meanwhile; an existing mutable
    borrow is still rejected.
    """
    if verb != 'borrow':
        return f'{place}.{verb}()'
    return f'unsafe{{{place}.try_borrow_unguarded()}}.expect("already mutably borrowed")'


def _open(emitter, place, kind, site, verb, length):
    """Borrow the list held at ``place`` (a reference to a row of ``kind``)."""
    if type(kind) is ListType:
        return _unguarded(place, verb)
    from .native import _string
    target = _row(kind)
    arms = []
    for choice in kind.alternatives:
        variant = union_variant(kind, choice)
        if choice is target:
            arms.append(f'{variant}(row)=>{_unguarded("row", verb)}')
            continue
        name = _SCALARS[choice]
        message = (f"TypeError: object of type '{name}' has no len()" if length
                   else f"TypeError: '{name}' object is not subscriptable")
        failure = emitter.at(f'Err::<(),String>({_string(message)}.to_owned())', site)
        arms.append(f'{variant}(_)=>{{{failure};unreachable!()}}')
    return f'match {place}{{{",".join(arms)}}}'


def _walk(emitter, owner, levels):
    """Setup code, a reference to the selected item and the item's kind."""
    code, place, physical = _owner(emitter, owner)
    kind = _kind(emitter, owner)
    for level in levels:
        more, value = emitter.capture(emitter.expression(level.slice))
        guard, offset, item = emitter.fresh(), emitter.fresh(), emitter.fresh()
        checked = emitter.at(f'class_index(&({emitter.number(value)}),{guard}.len())', level)
        opened = place if physical else _open(emitter, place, kind, level, "borrow", False)
        code += f'{more}let {guard}={opened};let {offset}={checked};let {item}=&{guard}[{offset}];'
        place, kind, physical = item, _row(kind).element, False
    return code, place, kind


def read(emitter, node):
    from .native_classes import Expression
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Subscript):
        chain = _levels(emitter, node)
        if chain is None:
            return None
        code, place, kind = _walk(emitter, *chain)
        item = emitter.fresh()
        raw = f'{{{code}let {item}=(*{place}).clone();{item}}}'
        from .native_list_positions import project_element
        return project_element(emitter, raw, kind, emitter.kind(node), node)
    if (isinstance(node, ast.Call) and len(node.args) == 1 and not node.keywords
            and isinstance(node.func, ast.Name) and isinstance(node.args[0], ast.Subscript)):
        from .references import BuiltinIdentity
        identity = emitter.model.builtin_identity(emitter.plan, node.func, {})
        if not isinstance(identity, BuiltinIdentity) or identity.name != 'len':
            return None
        argument = node.args[0]
        chain = _levels(emitter, argument)
        if chain is None or _row(_kind(emitter, argument)) is None:
            return None
        code, place, kind = _walk(emitter, *chain)
        guard, length = emitter.fresh(), emitter.fresh()
        opened = _open(emitter, place, kind, node, 'borrow', True)
        return Expression(f'{{{code}let {guard}={opened};let {length}=class_from_usize({guard}.len());{length}}}', 'int')
    return None


def store(emitter, target, value):
    """``a[i]...[j] = value`` with a pure target chain and an evaluated value."""
    if not isinstance(target, ast.Subscript) or not isinstance(target.value, ast.Subscript):
        return None
    if isinstance(target.slice, ast.Slice) or not _pure(emitter, target.slice):
        return None
    chain = _levels(emitter, target.value)
    row = _kind(emitter, target.value)
    if chain is None or type(row) is not ListType:
        return None
    code, place, _ = _walk(emitter, *chain)
    more, index = emitter.capture(emitter.expression(target.slice))
    items, offset = emitter.fresh(), emitter.fresh()
    checked = emitter.at(f'class_index(&({emitter.number(index)}),{items}.len()).map_err(|error|class_index_error(error,"IndexError: list assignment index out of range"))', target)
    stored = emitter.coerce(value, row.element, target)
    return (f'{{{code}{more}let mut {items}={place}.borrow_mut();'
            f'let {offset}={checked};{items}[{offset}]={stored};}}')
