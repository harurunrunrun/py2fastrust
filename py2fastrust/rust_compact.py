"""Shorten generated Rust source without changing what it does.

The pass works on Rust tokens. It renames identifiers that only the generator
defines, shares repeated string literals through constants, drops comments and
indentation, and keeps every line break of the original program.
"""

import re
from collections import Counter

_WORD = re.compile(r'r#[A-Za-z_][A-Za-z0-9_]*|[A-Za-z_][A-Za-z0-9_]*')
_NUMBER = re.compile(r'[0-9][0-9A-Za-z_]*(?:\.[0-9][0-9A-Za-z_]*)?(?:[eE][+-]?[0-9_]+[A-Za-z0-9_]*)?')
_RAW = re.compile(r'(?:br|r|cr)(#*)"')
_OWNED = re.compile(r'(?:class|native|wide)_[A-Za-z0-9_]+|(?:Native|Class|Wide)[A-Z][A-Za-z0-9_]*'
                    r'|(?:NATIVE|CLASS|WIDE)_[A-Z0-9_]+')
_INLINE = re.compile(r'\{([A-Za-z_][A-Za-z0-9_]*)[}:]')
_KEYWORDS = set('''as async await break const continue crate dyn else enum extern false fn for if impl in let loop
match mod move mut pub ref return self Self static struct super trait true type unsafe use where while abstract become
box do final macro override priv typeof unsized virtual yield try gen union safe i8 i16 i32 i64 i128 isize u8 u16 u32
u64 u128 usize f32 f64 bool char str'''.split())
# Macros whose literal arguments must stay literals.
_LITERAL_MACROS = {'concat', 'env', 'option_env', 'include', 'include_str', 'include_bytes', 'stringify',
                   'compile_error', 'asm', 'global_asm'}


class _Token:
    __slots__ = ('kind', 'text')

    def __init__(self, kind, text):
        self.kind = kind
        self.text = text


def _tokens(source):
    """Split Rust source into tokens; None if the text is not understood."""
    result = []
    index, size = 0, len(source)
    while index < size:
        char = source[index]
        if char == '\n':
            result.append(_Token('newline', '\n'))
            index += 1
        elif char in ' \t\r':
            end = index
            while end < size and source[end] in ' \t\r':end += 1
            result.append(_Token('space', source[index:end]))
            index = end
        elif source.startswith('//', index):
            end = source.find('\n', index)
            end = size if end < 0 else end
            result.append(_Token('comment', source[index:end]))
            index = end
        elif source.startswith('/*', index):
            depth, end = 0, index
            while end < size:
                if source.startswith('/*', end):depth += 1;end += 2
                elif source.startswith('*/', end):
                    depth -= 1;end += 2
                    if depth == 0:break
                else:end += 1
            if depth:return None
            result.append(_Token('block', source[index:end]))
            index = end
        elif (raw := _RAW.match(source, index)) is not None:
            close = '"' + raw.group(1)
            end = source.find(close, raw.end())
            if end < 0:return None
            end += len(close)
            result.append(_Token('bytes' if source[index] == 'b' else 'string', source[index:end]))
            index = end
        elif char == '"' or (char in 'bc' and source.startswith('"', index + 1)):
            start = index + (char != '"')
            end = start + 1
            while end < size and source[end] != '"':
                end += 2 if source[end] == '\\' else 1
            if end >= size:return None
            result.append(_Token('string' if char != 'b' else 'bytes', source[index:end + 1]))
            index = end + 1
        elif char == "'" or (char == 'b' and source.startswith("'", index + 1)):
            start = index + (char == 'b')
            if source.startswith('\\', start + 1):
                end = start + 1
                while end < size and source[end] != "'":
                    end += 2 if source[end] == '\\' else 1
                if end >= size:return None
                result.append(_Token('char', source[index:end + 1]))
                index = end + 1
            elif start + 2 < size and source[start + 2] == "'":
                result.append(_Token('char', source[index:start + 3]))
                index = start + 3
            elif char == "'":
                word = _WORD.match(source, index + 1)
                if word is None:return None
                result.append(_Token('lifetime', "'" + word.group(0)))
                index = word.end()
            else:
                return None
        elif char.isdigit():
            number = _NUMBER.match(source, index)
            text = number.group(0)
            # A range or method on an integer is not part of the number.
            if '.' in text and not re.match(r'[0-9_]+\.[0-9]', text):text = text.split('.')[0]
            result.append(_Token('number', text))
            index += len(text)
        elif char.isalpha() or char == '_':
            word = _WORD.match(source, index)
            result.append(_Token('word', word.group(0)))
            index = word.end()
        elif ord(char) > 127:
            return None
        else:
            result.append(_Token('punct', char))
            index += 1
    return result


def _protected(tokens):
    """Identifiers whose spelling the program can observe."""
    names = set()
    for token in tokens:
        if token.kind == 'string':names.update(_INLINE.findall(token.text))
    # Debug formatting prints the names of a derived type and its fields.
    debug = False
    depth = None
    for position, token in enumerate(tokens):
        if token.kind == 'punct' and token.text == '#' and position + 2 < len(tokens):
            attribute = ''.join(item.text for item in tokens[position:position + 40] if item.kind in ('word', 'punct'))
            if attribute.startswith('#[derive(') and 'Debug' in attribute.split(')')[0]:debug = True
            continue
        if debug:
            if token.kind == 'word':names.add(token.text)
            if token.kind == 'punct' and token.text in '{(':
                depth = (depth or 0) + 1
            elif token.kind == 'punct' and token.text in '})':
                depth = (depth or 0) - 1
                if depth == 0:debug, depth = False, None
            elif token.kind == 'punct' and token.text == ';' and not depth:
                debug, depth = False, None
    return names


def _significant(tokens, position, step):
    position += step
    while 0 <= position < len(tokens) and tokens[position].kind in ('space', 'newline', 'comment', 'block'):
        position += step
    return tokens[position] if 0 <= position < len(tokens) else None


def _shareable(tokens):
    """Positions of string literals that may become constant references."""
    shareable = []
    macros = []
    attribute = 0
    previous = None
    for position, token in enumerate(tokens):
        if token.kind in ('space', 'newline', 'comment', 'block'):continue
        if token.kind == 'punct':
            if token.text == '#' :
                after = _significant(tokens, position, 1)
                if after is not None and after.text in ('[', '!'):attribute += 1
            if token.text in '([{':
                macro = previous is not None and previous.text == '!'
                name = _significant(tokens, position - 1, -1) if macro else None
                macros.append((macro, name.text if name is not None else None))
                if attribute and len(macros) > 0 and token.text == '[' and previous is not None and previous.text in '#!':
                    macros[-1] = ('attribute', None)
            elif token.text in ')]}' and macros:
                kind, _ = macros.pop()
                if kind == 'attribute':attribute -= 1
        elif token.kind == 'string':
            inside = macros[-1] if macros else (False, None)
            # Any direct macro argument may be a format string.
            first = inside[0] is True
            literal = any(kind is True and name in _LITERAL_MACROS for kind, name in macros)
            external = previous is not None and previous.text == 'extern'
            if not (attribute or first or literal or external):shareable.append(position)
        previous = token
    return shareable


def _names(taken, first, rest):
    """Short identifiers in one naming style that the program does not use."""
    length = 1
    while True:
        count = len(first) * len(rest) ** (length - 1)
        for number in range(count):
            text = first[number % len(first)]
            number //= len(first)
            for _ in range(length - 1):
                text += rest[number % len(rest)]
                number //= len(rest)
            if text not in taken and text not in _KEYWORDS:
                taken.add(text)
                yield text
        length += 1


_LOWER = 'abcdefghijklmnopqrstuvwxyz'
_UPPER = _LOWER.upper()


def _style(name):
    """The naming-lint style of an identifier: snake, camel or upper case."""
    if name[0].isupper():
        return 'upper' if name.upper() == name else 'camel'
    return 'snake'


def _joins(left, right):
    """Whether two adjacent tokens would lex differently without a space."""
    if left.kind in ('word', 'number', 'lifetime') and right.kind in ('word', 'number', 'string', 'bytes', 'char', 'lifetime'):
        return True
    # A literal followed by an identifier would read as a literal suffix ('0'as).
    if left.kind in ('string', 'bytes', 'char') and right.kind in ('word', 'number'):return True
    if left.kind == 'punct' and right.kind == 'punct':return True
    if left.kind == 'number' and right.kind == 'punct' and right.text == '.':return True
    if left.kind == 'punct' and left.text == '/' and right.kind in ('comment', 'block'):return True
    return False


def _exception_names():
    import builtins
    return frozenset(name for name, value in vars(builtins).items()
                     if isinstance(value, type) and issubclass(value, BaseException))


_EXCEPTION = re.compile(r'"([A-Z][A-Za-z]*): [^"\\]*(?:\\.[^"\\]*)*"')


def unobserved_messages(units):
    """Python string constants if no exception text is observable, else None.

    Handlers match a raised error by the class name before its first colon,
    so only a bound exception, or a traceback API, can read the message.
    """
    import ast
    texts = set()
    for unit in units:
        for node in ast.walk(unit.tree):
            if isinstance(node, ast.ExceptHandler) and node.name is not None:return None
            if isinstance(node, ast.Attribute) and node.attr in _TRACEBACK:return None
            if isinstance(node, ast.Name) and node.id in _TRACEBACK:return None
            if isinstance(node, ast.alias) and node.name.split('.')[0] in ('traceback', 'logging'):return None
            if isinstance(node, ast.Constant) and isinstance(node.value, str):texts.add(node.value)
    return texts


_TRACEBACK = {'exc_info', 'exception', 'excepthook', 'format_exc', 'print_exc', 'format_exception', 'print_exception'}


def _shorten(tokens, texts):
    """Keep only the class name of builtin exception messages."""
    names = _exception_names()
    for position, token in enumerate(tokens):
        if token.kind != 'string':continue
        match = _EXCEPTION.fullmatch(token.text)
        if match is None or match.group(1) not in names:continue
        inner = token.text[1:-1]
        # A format string must keep a placeholder for every argument.
        if '{' in inner or '}' in inner:continue
        if any(inner in text or (len(text) >= 3 and text in inner) for text in texts):continue
        tokens[position] = _Token('string', '"' + match.group(1) + '"')


_TRAIT_METHODS = {
    # std::fmt::Write and std::io::Write provide only these methods (and the
    # write!/writeln! macros, which call write_fmt).
    'Write': {'write', 'writeln', 'write_fmt', 'write_str', 'write_char', 'write_all', 'flush',
              'by_ref', 'write_vectored', 'write_all_vectored'},
}
_SKIPPED = ('space', 'newline', 'comment', 'block')


def _pairs(tokens):
    """Matching bracket positions, or None if unbalanced."""
    pairs, stack = {}, []
    for index, token in enumerate(tokens):
        if token.kind != 'punct':continue
        if token.text in '([{':stack.append(index)
        elif token.text in ')]}':
            if not stack:return None
            opening = stack.pop()
            pairs[opening] = index
            pairs[index] = opening
    return None if stack else pairs


def _significant_positions(tokens, start, end):
    return [index for index in range(start, end) if tokens[index].kind not in _SKIPPED]


def _enclosing_block(tokens, pairs, index):
    depth = 0
    for position in range(index - 1, -1, -1):
        token = tokens[position]
        if token.kind != 'punct':continue
        if token.text in ')]}':depth += 1
        elif token.text in '([{':
            if depth == 0:
                return (position, pairs[position]) if token.text == '{' else None
            depth -= 1
    return None


def _statement_end(tokens, pairs, index):
    position = index
    while position < len(tokens):
        token = tokens[position]
        if token.kind == 'punct':
            if token.text in '([{':position = pairs[position]
            elif token.text in ')]}':return None
            elif token.text == ';':return position
        position += 1
    return None


def _named(tokens, start, end, name):
    for index in range(start, end):
        token = tokens[index]
        if token.kind == 'word' and token.text == name:return True
        if token.kind == 'string' and ('{' + name + '}' in token.text or '{' + name + ':' in token.text):return True
    return False


def _pure_initializer(tokens, positions):
    texts = [tokens[position].text for position in positions]
    if len(texts) == 3 and tokens[positions[0]].kind == 'word' and texts[1:] == ['{', '}'] and texts[0][:1].isupper():
        return True  # an empty struct value
    if len(positions) != 1:return False
    token = tokens[positions[0]]
    return token.kind in ('number', 'string', 'char') or token.kind == 'word' and token.text not in _KEYWORDS - {'self', 'true', 'false'}


def _write_only(tokens, pairs, start, end, name):
    """Positions of `name = ...;` statements if they are the name's only uses."""
    writes = []
    for index in range(start, end):
        token = tokens[index]
        if token.kind == 'string' and ('{' + name + '}' in token.text or '{' + name + ':' in token.text):return None
        if token.kind != 'word' or token.text != name:continue
        before = _significant(tokens, index, -1)
        after = _significant(tokens, index, 1)
        following = _significant(tokens, tokens.index(after, index) if after is not None else index, 1) if after is not None else None
        if (before is None or before.kind != 'punct' or before.text not in ';{}'
                or after is None or after.kind != 'punct' or after.text != '='
                or following is not None and following.kind == 'punct' and following.text in '=>'):
            return None
        writes.append(index)
    return writes


def _tail_block(tokens, pairs, block, after):
    """A block in tail position of its enclosing block whose rest is one expression."""
    depth = 0
    for position in after:
        text = tokens[position].text
        if tokens[position].kind == 'punct' and text in '([{':depth += 1
        elif tokens[position].kind == 'punct' and text in ')]}':depth -= 1
        elif depth == 0 and (text in (';', 'let') or text.startswith("'")):return False
    previous = [position for position in range(block[0] - 1, -1, -1) if tokens[position].kind not in _SKIPPED]
    following = [position for position in range(block[1] + 1, len(tokens)) if tokens[position].kind not in _SKIPPED]
    if not previous or not following:return False
    if tokens[previous[0]].kind != 'punct' or tokens[previous[0]].text not in (';', '{', '}'):return False
    if tokens[following[0]].kind != 'punct' or tokens[following[0]].text != '}':return False
    # A `{...}` right after `}` that closes an if/match arm body would join it.
    if tokens[previous[0]].text == '}':
        opener = next((key for key, value in pairs.items() if value == previous[0]), None)
        before = [position for position in range(opener - 1, -1, -1) if tokens[position].kind not in _SKIPPED] if opener is not None else []
        if not before or tokens[before[0]].text not in (';', '{', '}'):return False
    return True


def remove_unused(tokens):
    """Drop unobservable local declarations and unused trait imports.

    A let binding goes when its name occurs nowhere else in the enclosing
    block and its initializer is a literal, None or a plain name, so it has no
    effect. A `use ... Write as _;` goes when nothing in its block calls a
    method of that trait. Line breaks are kept.
    """
    while True:
        pairs = _pairs(tokens)
        if pairs is None:return tokens
        removed = set()
        replacements = {}
        for index, token in enumerate(tokens):
            if token.kind != 'word' or token.text not in ('let', 'use') or index in removed:continue
            if any(position in replacements for position in range(index, index + 1)):continue
            end = _statement_end(tokens, pairs, index)
            block = _enclosing_block(tokens, pairs, index)
            if end is None or block is None:continue
            words = _significant_positions(tokens, index, end)
            texts = [tokens[position].text for position in words]
            if token.text == 'use':
                if texts[-3:] != ['Write', 'as', '_']:continue
                inside = range(block[0], block[1])
                if any(tokens[position].kind == 'word' and tokens[position].text in _TRAIT_METHODS['Write'] for position in inside):continue
            else:
                cursor = 1
                if cursor < len(texts) and texts[cursor] == 'mut':cursor += 1
                if cursor >= len(texts) or tokens[words[cursor]].kind != 'word':continue
                name = texts[cursor]
                if name == '_' or name in _KEYWORDS:continue
                # Only a plain `let name =` or `let name: T =` binding; a
                # destructuring pattern binds and uses other names.
                if cursor + 1 >= len(texts) or texts[cursor + 1] not in (':', '='):continue
                depth = 0
                equals = None
                for offset in range(cursor + 1, len(texts)):
                    text = texts[offset]
                    if text in '<([':depth += 1
                    elif text in '>)]':depth -= 1
                    elif text == '=' and depth == 0:
                        equals = offset
                        break
                if equals is None or not _pure_initializer(tokens, words[equals + 1:]):continue
                if _named(tokens, block[0], index, name):continue
                writes = _write_only(tokens, pairs, end + 1, block[1], name)
                if writes is None:continue
                for position in writes:
                    # `name = value;` keeps evaluating value, without storing it.
                    replacements[position] = [_Token('word', 'let'), _Token('space', ' '), _Token('word', '_')]
            removed.update(range(index, end + 1))
            # `{let t=x;{...}}` becomes `{...}`: once the binding goes, the
            # inner braces alone would be a block wrapped in a block.
            before = _significant_positions(tokens, block[0] + 1, index)
            after = _significant_positions(tokens, end + 1, block[1])
            if (not before and after and tokens[after[0]].text == '{' and tokens[after[0]].kind == 'punct'
                    and pairs.get(after[0]) == after[-1]):
                removed.update((after[0], after[-1]))
            elif not before and after and _tail_block(tokens, pairs, block, after):
                # `...;{let t=x;f()}}` becomes `...;f()}`: a tail block holding one
                # expression would draw rustc's unused_braces.
                removed.update(block)
        if not removed:return tokens
        result = []
        for index, token in enumerate(tokens):
            if index in replacements:result.extend(replacements[index])
            elif index not in removed or token.kind == 'newline':result.append(token)
        tokens = result


def compact(source, messages=None):
    """The compact equivalent of generated Rust source; unchanged if unsure.

    With ``messages`` (from ``unobserved_messages``), builtin exception
    messages keep only their class name, which is all a handler matches.
    """
    tokens = _tokens(source)
    if tokens is None:return source
    if messages is not None:_shorten(tokens, messages)
    tokens = remove_unused(tokens)
    taken = {token.text for token in tokens if token.kind == 'word'}
    protected = _protected(tokens)
    words = Counter(token.text for token in tokens if token.kind == 'word'
                    and _OWNED.fullmatch(token.text) and token.text not in protected)
    has_module = any(token.kind == 'word' and token.text == 'mod' for token in tokens)
    strings = Counter()
    shareable = [] if has_module else _shareable(tokens)
    for position in shareable:strings[tokens[position].text] += 1
    costs = {}
    for text, count in words.items():costs[('word', text)] = count * len(text)
    for text, count in strings.items():
        if count >= 2 and len(text) >= 6:costs[('string', text)] = count * len(text)
    used = taken | protected
    pools = {'snake': _names(used, _LOWER, _LOWER + '0123456789'),
             'camel': _names(used, _UPPER, _LOWER + '0123456789'),
             'upper': _names(used, _UPPER, _UPPER + '0123456789')}
    rename = {}
    constants = {}
    for key, _ in sorted(costs.items(), key=lambda item: -item[1]):
        if key[0] == 'word':rename[key[1]] = next(pools[_style(key[1])])
        else:constants[key[1]] = next(pools['upper'])
    shared = set(shareable)
    for position, token in enumerate(tokens):
        if token.kind == 'word' and token.text in rename:
            tokens[position] = _Token('word', rename[token.text])
        elif position in shared and token.text in constants:
            tokens[position] = _Token('word', constants[token.text])
    # The header comments before the first item are kept as written.
    output = []
    last = None
    pending = False
    header = True
    for token in tokens:
        if header:
            if token.kind in ('comment', 'newline', 'space', 'block'):
                output.append(token.text)
                continue
            header = False
        if token.kind in ('comment', 'block'):
            continue
        if token.kind == 'space':
            pending = True
            continue
        if token.kind == 'newline':
            output.append('\n')
            pending = False
            continue
        if pending and last is not None and not output[-1].endswith('\n') and _joins(last, token):
            output.append(' ')
        pending = False
        output.append(token.text)
        last = token
    text = ''.join(output)
    text = re.sub(r'\n[ \t]+', '\n', text)
    if constants:
        text = text.rstrip('\n') + '\n' + ''.join(f'const {name}:&str={literal};\n' for literal, name in constants.items())
    return text
