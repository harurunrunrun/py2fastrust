"""Keep the caller's execution context for callees that never read module globals.

A call into a function of another module rebinds the context to that module
(`with_module_view`), which clones the shared context fields. A callee whose
context parameter is only

* the receiver of a further module rebinding,
* read for its shared `control`, `io` or `modules` fields, or
* passed on to another such callee,

behaves identically with any module bound: every place that needs module
globals rebinds explicitly from static knowledge. For a binding whose context
reaches only such callees, the module expression is still evaluated (and
dropped), but the current context is borrowed instead of rebuilt.

This late pass runs on compiler-owned Rust after `native_scope_views`.
"""
from .native_scope_borrows import body_index
from .rust_pruning import _lex, _parse, _Unsupported


REBINDINGS = {'with_module_view', 'with_module'}
SHARED_FIELDS = {'control', 'io', 'modules'}


def _blocks(tokens, pairs):
    """Innermost enclosing `{` index for every token (or -1)."""
    enclosing = [-1] * len(tokens)
    stack = []
    for i, token in enumerate(tokens):
        enclosing[i] = stack[-1] if stack else -1
        if token.text == '{':
            stack.append(i)
        elif token.text == '}' and stack:
            stack.pop()
    return enclosing


def _functions(tokens, pairs, items, positions):
    """name -> (parameter, body open, body close) for top-level context functions."""
    result = {}
    counts = {}
    for i, token in enumerate(tokens[:-1]):
        if token.text == 'fn':
            counts[tokens[i+1].text] = counts.get(tokens[i+1].text, 0) + 1
    for item in items:
        if item.kind != 'fn' or counts.get(item.name) != 1:
            continue
        first = positions[item.start]
        declaration = next(i for i in range(first, len(tokens)) if tokens[i].text == 'fn')
        if any(token.text in {'async', 'const', 'unsafe', 'extern'} for token in tokens[first:declaration]):
            continue
        opening = declaration + 2
        if tokens[opening].text != '(':
            continue
        closing = pairs[opening]
        parameter = [token.text for token in tokens[opening+1:closing]]
        if len(parameter) < 4 or parameter[1:4] != [':', '&', 'ClassScope'] or (len(parameter) > 4 and parameter[4] != ','):
            continue
        body = body_index(tokens, pairs, opening, item.end)
        if body is None:
            continue
        result[item.name] = (parameter[0], body, pairs[body])
    # A name used other than as a direct call could be called through a
    # pointer with any context; keep those functions as they are.
    escaped = {token.text for i, token in enumerate(tokens[:-1])
               if token.text in result and (not i or tokens[i-1].text != 'fn') and tokens[i+1].text != '('}
    return {name: value for name, value in result.items() if name not in escaped}


def _shadow(tokens, pairs, i, name):
    """End index (`;`) of `let NAME=NAME.with_module(_view)(..);` starting at i, else None."""
    if [token.text for token in tokens[i:i+5]] != ['let', name, '=', name, '.'] or tokens[i+5].text not in REBINDINGS:
        return None
    if tokens[i+6].text != '(':
        return None
    stop = pairs[i+6]
    return stop + 1 if stop + 1 < len(tokens) and tokens[stop+1].text == ';' else None


def _direct_argument(tokens, i, callees):
    """`callee(&NAME, ...)` with NAME at i."""
    return (i >= 3 and tokens[i-1].text == '&' and tokens[i-2].text == '(' and tokens[i-3].text in callees
            and (i < 4 or tokens[i-4].text not in {'.', ':', '::'})
            and tokens[i+1].text in {',', ')'})


def _shadows(tokens, pairs, enclosing, name, start, end):
    """[(end of binding, block open)] for context rebindings within [start, end)."""
    found = []
    for i in range(start, end):
        if tokens[i].text == 'let':
            stop = _shadow(tokens, pairs, i, name)
            if stop is not None:
                found.append((stop, enclosing[i]))
    return found


def _shadowed(shadows, pairs, i):
    return any(stop < i and (block < 0 or block < i < pairs[block]) for stop, block in shadows)


def _independent(tokens, pairs, enclosing, functions):
    candidates = set(functions)
    while True:
        removed = set()
        for name in candidates:
            parameter, body, end = functions[name]
            shadows = _shadows(tokens, pairs, enclosing, parameter, body+1, end)
            for i in range(body+1, end):
                if tokens[i].text != parameter:
                    continue
                if _shadowed(shadows, pairs, i):
                    continue
                if tokens[i-1].text == 'let':
                    if _shadow(tokens, pairs, i-1, parameter) is None:
                        removed.add(name)
                        break
                    continue
                if tokens[i+1].text == '.' and tokens[i+2].text in REBINDINGS | SHARED_FIELDS:
                    continue
                if _direct_argument(tokens, i, candidates):
                    continue
                removed.add(name)
                break
        if not removed:
            return candidates
        candidates -= removed


def apply(source, model):
    info = {'sites': 0}
    model.scope_module_skips = info
    if 'ClassScopeView' not in source:
        info['reason'] = 'no execution-context views'
        return source
    try:
        tokens, comments, pairs = _lex(source)
        items = _parse(source, tokens, comments, pairs)
        positions = {token.start: i for i, token in enumerate(tokens)}
        functions = _functions(tokens, pairs, items, positions)
        enclosing = _blocks(tokens, pairs)
        independent = _independent(tokens, pairs, enclosing, functions)
        info['functions'] = sorted(independent)
        edits = []
        for i, token in enumerate(tokens):
            if token.text != 'let' or i + 6 >= len(tokens) or tokens[i+5].text != 'with_module_view':
                continue
            name = tokens[i+1].text
            stop = _shadow(tokens, pairs, i, name)
            block = enclosing[i]
            if stop is None or block < 0:
                continue
            end = pairs[block]
            uses = [j for j in range(stop+1, end) if tokens[j].text == name]
            if not uses or any(tokens[j-1].text == 'let' for j in uses):
                continue
            if not all(_direct_argument(tokens, j, independent) for j in uses):
                continue
            argument_open = i + 6
            argument_close = pairs[argument_open]
            expression = source[tokens[argument_open].end:tokens[argument_close].start]
            replacement = f'{{let _={expression};ClassScopeView::Borrowed(&{name})}}'
            edits.append((tokens[i+3].start, tokens[argument_close].end, replacement))
        for start, end, replacement in sorted(edits, reverse=True):
            source = source[:start] + replacement + source[end:]
        info['sites'] = len(edits)
        return source
    except (_Unsupported, StopIteration, KeyError, IndexError) as error:
        info['reason'] = str(error) or type(error).__name__
        return source
