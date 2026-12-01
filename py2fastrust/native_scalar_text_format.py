"""Plain text formatting on the scalar path.

An f-string whose fields have no conversion and no format specification, and a
literal printf-style format with only ``%d``, ``%i``, ``%s`` and ``%%``
directives, render integers, booleans and text exactly as ``str`` does
(``%d``/``%i`` render a boolean as its integer value). Every operand is
evaluated left to right before the text is built. Other forms keep the frame
path, which implements the full format protocols.
"""
import ast

def _parse(text):
    """Split into len(kinds)+1 literal runs around the conversions."""
    runs, kinds, current, position = [], [], [], 0
    while True:
        start = text.find('%', position)
        if start < 0:
            current.append(text[position:])
            runs.append(''.join(current))
            return runs, kinds
        if start + 1 >= len(text):return None
        kind = text[start + 1]
        current.append(text[position:start])
        if kind == '%':
            current.append('%')
        elif kind in 'dis':
            runs.append(''.join(current))
            current = []
            kinds.append(kind)
        else:
            return None
        position = start + 2


def percent_operands(node):
    """The operand expressions of an admitted printf-style format, else None."""
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant)
            and isinstance(node.left.value, str)):
        return None
    parsed = _parse(node.left.value)
    if parsed is None:return None
    runs, kinds = parsed
    if isinstance(node.right, ast.Tuple):
        if any(isinstance(item, ast.Starred) for item in node.right.elts) or len(node.right.elts) != len(kinds):return None
        operands = list(node.right.elts)
    elif len(kinds) == 1 and not isinstance(node.right, (ast.Dict, ast.DictComp)):
        operands = [node.right]
    else:
        return None
    return runs, kinds, operands


def plain_joined(node):
    return isinstance(node, ast.JoinedStr) and all(
        isinstance(part, ast.Constant) and isinstance(part.value, str)
        or isinstance(part, ast.FormattedValue) and part.conversion == -1 and part.format_spec is None
        for part in node.values)


def admitted(unit):
    """True when every printf-style format in the unit is a plain one."""
    from .native_percent_format import _format_string
    return all(percent_operands(node) is not None for node in ast.walk(unit.tree) if _format_string(node))


def try_expression(emitter, node, environment):
    from .native import _Unsupported, _string, _text_expression
    from .literal_semantics import Literal
    if plain_joined(node):
        parts = [('text', part.value) if isinstance(part, ast.Constant) else ('s', part.value) for part in node.values]
    else:
        found = percent_operands(node)
        if found is None:return None
        runs, kinds, operands = found
        parts = [('text', runs[0])]
        for kind, operand, run in zip(kinds, operands, runs[1:]):
            parts += [(kind, operand), ('text', run)]
    emitter.has_extended_scalars = True
    prelude, writes = [], []
    for kind, value in parts:
        if kind == 'text':
            if value:
                literal = Literal.from_value(value)
                if literal is None:raise _Unsupported
                writes.append(f'native_text_out.push_str({_string(value)});')
            continue
        lowered = emitter.expression(value, environment)
        if lowered.kind not in {'int', 'bool', 'str'}:raise _Unsupported
        if kind in 'di' and lowered.kind == 'str':raise _Unsupported
        temporary = emitter.temporary()
        prelude.append(f'let {temporary} = {lowered.code};')
        if lowered.kind == 'str':
            writes.append(f'native_text_out.push_str(&({temporary}));')
        elif lowered.kind == 'bool':
            shown = ('"1"', '"0"') if kind in 'di' else ('"True"', '"False"')
            writes.append(f'native_text_out.push_str(if {temporary} {{ {shown[0]} }} else {{ {shown[1]} }});')
        else:
            writes.append(f'{{ use std::fmt::Write as _; let _ = write!(native_text_out, "{{}}", {temporary}); }}')
    code = '{ ' + ' '.join(prelude) + ' let mut native_text_out = String::new(); ' + ' '.join(writes) + ' native_text_out }'
    return _text_expression(code)
