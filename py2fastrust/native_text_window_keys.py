"""Dictionary queries keyed by a str slice borrow the sliced text.

``d.get(s[i:j])`` and ``s[i:j] in d`` build a new str only to hash it and
compare it with the stored keys. When ``s`` is a proved str, the bounds are
integers, the slice has no step and the dictionary stores exact str keys,
the query hashes the borrowed byte range instead: the stored key type hashes
and compares exactly as its text. Evaluation order and results are those of
the materialized query; the only difference is the absent temporary string.
"""
import ast


def _plain_text_dict(emitter, kind):
    from .native_class_mappings import mapping_kind
    from .native_classes import shape
    if not mapping_kind(kind):return False
    record = kind.record
    return record.category == 'dict' and record.flavor in {'dict', 'Counter'} and shape(record.key) == 'str'


def _sliced_text(emitter, node):
    from .native_classes import domain
    if not (isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice) and node.slice.step is None):return False
    if emitter.model.string_mode != 'ascii':return False
    if emitter.kind(node.value) != 'str' or emitter.kind(node) != 'str':return False
    return all(bound is None or domain(emitter.kind(bound)) in {'int', 'bool'} for bound in (node.slice.lower, node.slice.upper))


def _window(emitter, node):
    """Setup statements and a borrowed &str of the slice, in source order."""
    from .native_frame_slices import _bound
    emitter.model.native_frame_slices_required = True
    setup, text = emitter.capture(emitter.expression(node.value))
    names = []
    for bound in (node.slice.lower, node.slice.upper):
        if bound is None:
            names.append('None');continue
        before, value = emitter.capture(emitter.expression(bound))
        name = emitter.fresh()
        setup += before + 'let ' + name + '=' + _bound(emitter, node, value) + ';'
        names.append(name)
    indices, start = emitter.fresh(), emitter.fresh()
    setup += 'let ' + indices + '=' + emitter.at('native_slice_indices(' + text.code + '.byte_len(),' + names[0] + ',' + names[1] + ',None)', node) + ';'
    setup += 'let ' + start + '=' + indices + '.cursor as usize;'
    return setup, '&' + text.code + '.as_str()[' + start + '..' + start + '+' + indices + '.remaining]'


def emit_get(emitter, node):
    """``d.get(s[i:j])`` or ``d.get(s[i:j], default)``."""
    from .native_classes import Expression, shape
    function = node.func
    if not (isinstance(function, ast.Attribute) and function.attr == 'get' and 1 <= len(node.args) <= 2 and not node.keywords):return None
    if any(isinstance(argument, ast.Starred) for argument in node.args):return None
    owner_kind = emitter.kind(function.value)
    if not _plain_text_dict(emitter, owner_kind) or not _sliced_text(emitter, node.args[0]):return None
    wanted = emitter.kind(node)
    setup, owner = emitter.capture(emitter.expression(function.value))
    before, window = _window(emitter, node.args[0])
    setup += before
    if len(node.args) == 2:
        before, default = emitter.capture(emitter.expression(node.args[1]))
        setup += before
    else:default = Expression('()', 'none')
    found, value = emitter.fresh(), emitter.fresh()
    present = emitter.coerce(Expression(value, shape(owner_kind.record.value)), wanted, node)
    absent = emitter.coerce(default, wanted, node)
    code = ('{' + setup + 'let ' + found + '=' + owner.code + '.borrow().get_text(' + window + ').cloned();'
            'match ' + found + '{Some(' + value + ')=>' + present + ',None=>' + absent + '}}')
    return Expression(code, wanted)


def emit_membership(emitter, node):
    """``s[i:j] in d`` and ``s[i:j] not in d`` with one comparison."""
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn))):return None
    right = node.comparators[0]
    if not _plain_text_dict(emitter, emitter.kind(right)) or not _sliced_text(emitter, node.left):return None
    setup, window = _window(emitter, node.left)
    before, owner = emitter.capture(emitter.expression(right))
    found = emitter.fresh()
    code = '{' + setup + before + 'let ' + found + '=' + owner.code + '.borrow().contains_text(' + window + ');' + found + '}'
    from .native_classes import Expression
    if isinstance(node.ops[0], ast.NotIn):code = '!' + code
    return Expression(emitter.coerce(Expression(code, 'bool'), emitter.kind(node), node), emitter.kind(node))
