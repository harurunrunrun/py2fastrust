"""Direct Rust calls for recursive components of linked class programs.

A recursive source component normally runs as compiled futures on a heap
executor. Each member here gets three functions: a Result entry, a direct body
in which source calls are ordinary Rust calls, and the original future body.
The entry runs the direct body while this thread's native stack is within a
fixed budget and otherwise runs the future body on a nested executor that keeps
the logical Python depth, RecursionError limit and traceback frames. The future
body calls component members as futures, so arbitrarily deep recursion stays
on the heap.
"""


def _split(signature):
    """Top-level comma separated parameters of a Rust signature."""
    parts, depth, current = [], 0, ''
    for character in signature:
        if character in '<([':depth += 1
        elif character in '>)]':depth -= 1
        if character == ',' and depth == 0:
            parts.append(current);current = ''
        else:current += character
    if current.strip():parts.append(current)
    return [part.strip() for part in parts if part.strip()]


def generate(emitter):
    model = emitter.model
    plan = emitter.plan
    name = emitter.function_name(plan)
    direct_emitter = model.emitter(plan)
    direct_emitter.hybrid_variant = True
    direct = direct_emitter.generate()
    header = 'fn ' + name + '('
    if direct.count(header) != 1:
        raise RuntimeError('hybrid recursion expects one direct function definition')
    start = direct.index(header) + len(header)
    depth, index = 1, start
    while depth:
        if direct[index] == '(':depth += 1
        elif direct[index] == ')':depth -= 1
        index += 1
    signature = direct[start:index - 1]
    tail = direct[index:]
    result = tail[tail.index('->') + 2:tail.index('{')].strip()
    direct = direct.replace(header, 'fn ' + name + '_direct(', 1)
    model.hybrid_async_body = plan.index
    try:
        future_emitter = model.emitter(plan)
        future_emitter.hybrid_variant = True
        future = future_emitter.generate()
    finally:
        model.hybrid_async_body = None
    names = [part.split(':', 1)[0].strip() for part in _split(signature)]
    arguments = ','.join(names)
    scope = 'class_scope'
    if names[0] != scope:
        raise RuntimeError('hybrid recursion expects the class scope as the first parameter')
    # Only context clones appear in the entry, so the ordinary context-borrow
    # pass can give the entry and its direct body a borrowed context.
    cloned = ','.join([scope + '.clone()'] + names[1:])
    entry = ('fn ' + name + '(' + signature + ')->' + result + '{'
             'if class_hybrid_direct(){return ' + name + '_direct(' + cloned + ');}'
             'let class_hybrid_scope=' + scope + '.clone();'
             'class_execute_nested(&class_hybrid_scope,' + name + '_async(' + cloned + '))}')
    return direct + '\n' + future + '\n' + entry
