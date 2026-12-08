"""deque ``+``, ``*`` and in-place ``*=`` following Modules/_collectionsmodule.c (3.14).

deque_concat copies the left deque (keeping its maxlen) and extends the copy
with the items of another deque; any other right operand raises TypeError.
deque_inplace_repeat clears the deque for n <= 0 and otherwise appends the
current items n - 1 more times, trimming from the left under maxlen; only the
repetitions that can still be visible under maxlen are performed. ``deque * n``
repeats a copy. Repeat counts convert like PyNumber_AsSsize_t with
OverflowError.
"""
import ast

INTEGERS = frozenset({'int', 'bool', 'int_bool'})


def _deques(kind):
    from .native_class_deques import DequeType
    from .native_types import alternatives
    kinds = alternatives(kind)
    if kinds and all(isinstance(item, DequeType) for item in kinds):return kinds
    return None


def analyze(model, plan, node, operator, left, right, identity):
    from .native_classes import shape
    from .native_types import alternatives
    if not isinstance(operator, (ast.Add, ast.Mult)):return None
    lefts = _deques(shape(left))
    if lefts is None:return None
    kind = shape(right)
    if kind is None:
        return model.cell(plan, node, identity=identity) if not model.final else None
    rights = alternatives(kind)
    if isinstance(operator, ast.Mult) and not set(rights) <= INTEGERS:return None
    if isinstance(operator, ast.Add):
        for other in rights:
            if _deques(other):
                for owner in lefts:model.deques._contribute(owner.record.element, other.record.element, node)
    if isinstance(node, ast.AugAssign) and isinstance(operator, ast.Mult):
        return left
    result = model.cell(plan, node, identity=identity)
    model.deques._contribute(result, left, node)
    return result


def _repeat(emitter, owner, count):
    """deque_inplace_repeat on the deque bound to ``owner``; ``count`` is an isize."""
    deque, items, size, reps, item = (emitter.fresh() for _ in range(5))
    return ('{let mut ' + deque + '=' + owner + '.borrow_mut();if ' + count + '<=0{' + deque + '.clear();}else{'
            'let ' + items + ':Vec<_>=' + deque + '.iter().cloned().collect();let ' + size + '=' + items + '.len();'
            'if ' + size + '>0&&' + count + '>1{let mut ' + reps + '=(' + count + '-1) as usize;'
            'if let Some(limit)=' + deque + '.maxlen{' + reps + '=' + reps + '.min((limit+' + size + '-1)/' + size + ');}'
            'else if ' + size + '.checked_mul(' + count + ' as usize).map_or(true,|total|total>isize::MAX as usize){return Err("MemoryError".to_owned());}'
            'for _ in 0..' + reps + '{for ' + item + ' in ' + items + '.iter(){' + deque + '.push_back(' + item + '.clone())?;}}}}}')


def _count(emitter, node, value):
    from .native_classes import Expression
    from .native_unions import project, union_kind

    def leaf(kind, code):
        number = emitter.number(Expression('(' + code + ').clone()', kind))
        wide = '(' + number + ').to_i128()' if emitter.model.integer == 'bigint' else 'Some((' + number + ') as i128)'
        return emitter.at('(' + wide + ').and_then(|value|isize::try_from(value).ok()).ok_or_else(||"OverflowError: cannot fit \'int\' into an index-sized integer".to_owned())', node)
    return project(value.kind, value.code, leaf) if union_kind(value.kind) else leaf(value.kind, value.code)


def emit(emitter, operator, left, right, node, wanted):
    from .native_classes import Expression, shape
    from .native_unions import project, union_kind
    from .native_class_builtins import _type_name
    if not isinstance(operator, (ast.Add, ast.Mult)) or _deques(left.kind) is None:return None
    if isinstance(operator, ast.Mult) and not set(_alternatives(right.kind)) <= INTEGERS:return None
    a, b = emitter.fresh(), emitter.fresh()
    setup = 'let ' + a + '=(' + left.code + ').clone();let ' + b + '=(' + right.code + ').clone();'

    def copy(kind, code):
        return 'Rc::new(RefCell::new(ClassDeque::from_deque(' + emitter.at('native_deque_mapped_copy(&(' + code + ').borrow(),|value|value.clone())', node) + ')))'

    if isinstance(operator, ast.Mult):
        count = emitter.fresh()
        setup += 'let ' + count + ':isize=' + _count(emitter, node, Expression(b, right.kind)) + ';'
        if isinstance(node, ast.AugAssign):
            def inplace(kind, code):
                held = emitter.fresh()
                return '{let ' + held + '=(' + code + ').clone();' + _repeat(emitter, held, count) + '}'
            body = project(left.kind, a, inplace) if union_kind(left.kind) else inplace(left.kind, a)
            return Expression('{' + setup + emitter.at('(||->Result<(),String>{' + body + ';Ok(())})()', node) + ';' + a + '}', left.kind)

        def repeated(kind, code):
            fresh = emitter.fresh()
            value = emitter.coerce(Expression(fresh, kind), wanted, node)
            return '{let ' + fresh + '=' + copy(kind, code) + ';' + emitter.at('(||->Result<(),String>{' + _repeat(emitter, fresh, count) + ';Ok(())})()', node) + ';' + value + '}'
        body = project(left.kind, a, repeated) if union_kind(left.kind) else repeated(left.kind, a)
        return Expression('{' + setup + body + '}', wanted)

    def concat(kind, code):
        def with_right(other, text):
            if _deques(other) is None:
                name = _type_name(emitter, Expression('(' + text + ').clone()', other), node)
                return emitter.at('Err::<' + emitter.rust_type(wanted) + ',String>(format!("TypeError: can only concatenate deque (not \\"{}\\") to deque",' + name + '))', node)
            fresh, items, item = emitter.fresh(), emitter.fresh(), emitter.fresh()
            element = Expression(item + '.clone()', shape(other.record.element))
            pushed = emitter.at(fresh + '.borrow_mut().push_back(' + emitter.coerce(element, shape(kind.record.element), node) + ')', node)
            value = emitter.coerce(Expression(fresh, kind), wanted, node)
            return ('{let ' + fresh + '=' + copy(kind, code) + ';let ' + items + ':Vec<_>=(' + text + ').borrow().iter().cloned().collect();'
                    'for ' + item + ' in ' + items + '.iter(){' + pushed + ';}' + value + '}')
        return project(right.kind, b, with_right) if union_kind(right.kind) else with_right(right.kind, b)
    body = project(left.kind, a, concat) if union_kind(left.kind) else concat(left.kind, a)
    return Expression('{' + setup + body + '}', wanted)


def _alternatives(kind):
    from .native_types import alternatives
    return alternatives(kind) or ()


def comparison(emitter, operator, left, right, node):
    """deque_richcompare: items compared with == up to the first difference, then sizes (or that item)."""
    from .native_classes import Expression, shape, domain, ClassUnsupported
    from .native_types import alternatives
    symbols = {ast.Eq: '==', ast.NotEq: '!=', ast.Lt: '<', ast.LtE: '<=', ast.Gt: '>', ast.GtE: '>='}
    if type(operator) not in symbols:return None
    flags = [_deques(value.kind) is not None and len(_deques(value.kind)) == 1 for value in (left, right)]
    if not all(flags):
        if any(flags) and isinstance(operator, (ast.Eq, ast.NotEq)) and not any(_deques(value.kind) and len(_deques(value.kind)) > 1 for value in (left, right)):
            return str(isinstance(operator, ast.NotEq)).lower()
        return None
    for value in (left, right):
        element = shape(value.kind.record.element)
        if element is not None and any(domain(choice) == 'object' for choice in alternatives(element)):
            raise ClassUnsupported(node, 'comparing deques of source instances needs __eq__ dispatch with the deque mutation check; builtin element values are implemented', proof='deque comparison protocol')
    a, b, x, y, k, la, lb = (emitter.fresh() for _ in range(7))
    first = Expression(x + '[' + k + '].clone()', shape(left.kind.record.element))
    second = Expression(y + '[' + k + '].clone()', shape(right.kind.record.element))
    equal = emitter.comparison(ast.Eq(), first, second, node)
    differ = str(isinstance(operator, ast.NotEq)).lower() if isinstance(operator, (ast.Eq, ast.NotEq)) else emitter.comparison(type(operator)(), first, second, node)
    sizes = '(' + la + symbols[type(operator)] + lb + ')'
    code = ('{let ' + a + '=(' + left.code + ').clone();let ' + b + '=(' + right.code + ').clone();'
            'let ' + x + ':Vec<_>=' + a + '.borrow().iter().cloned().collect();let ' + y + ':Vec<_>=' + b + '.borrow().iter().cloned().collect();'
            'let (' + la + ',' + lb + ')=(' + x + '.len(),' + y + '.len());')
    if isinstance(operator, (ast.Eq, ast.NotEq)):
        code += 'if ' + la + '!=' + lb + '{' + str(isinstance(operator, ast.NotEq)).lower() + '}else{'
    else:code += '{'
    code += ('let mut ' + k + '=0_usize;while ' + k + '<' + la + '&&' + k + '<' + lb + '{if !(' + equal + '){break;}' + k + '+=1;}'
             'if ' + k + '>=' + la + '||' + k + '>=' + lb + '{' + sizes + '}else{' + differ + '}}}')
    return code
