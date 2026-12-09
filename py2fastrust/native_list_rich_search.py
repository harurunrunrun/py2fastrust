"""List searches and list equality whose items call a source rich comparison (Objects/listobject.c, 3.14).

list.count/index/remove and ``in`` compare ``PyObject_RichCompareBool(item, value, Py_EQ)``:
the identity shortcut first, then ``item == value`` with the ordinary reflected
dispatch. ``==``/``!=`` between lists follow list_richcompare: different sizes
decide at once, identical items are skipped, and the first unequal pair decides.

A source ``__eq__`` can mutate the list, so every step re-reads the live length,
clones the item handle and releases the list borrow before the callback runs.
"""
import ast

SEARCHES = frozenset({'count', 'index', 'remove'})


def _rich(model, kind):
    return model.operators._has_comparison(kind)


def _sites(model):
    return model.__dict__.setdefault('list_rich_searches', {})


def analyze_item_equality(model, plan, node, identity, item, value, environment):
    """Register the implicit rich equality operation of a container search."""
    from .native_classes import shape
    if not (_rich(model, shape(item)) or _rich(model, shape(value))):
        return False
    model.operators.comparison(plan, node, identity, ast.Eq(), item, value, environment)
    model.exceptions.require(node)
    return True


def analyze_method(model, plan, node, name, receiver, value, environment):
    """Register source equality for list.count, list.index and list.remove."""
    if name not in SEARCHES or not analyze_item_equality(model, plan, node, 'list_search', receiver.args[0], value, environment):
        return False
    _sites(model)[plan.index, id(node)] = name
    return True


def _list(kind):
    from .native_types import ListType
    return isinstance(kind, ListType)


def analyze_compare(operators, plan, node, index, operator, left, right, environment):
    """``x in list`` and ``list == list`` over items with source comparisons; the bool result cell or None."""
    from .native_classes import shape, Cell
    model = operators.model
    a, b = shape(left), shape(right)
    if isinstance(operator, (ast.In, ast.NotIn)) and _list(b):
        if not (_rich(model, b.element) or _rich(model, a)):
            return None
        operators.comparison(plan, node, ('item', index), ast.Eq(), right.root().args[0], left, environment)
        kind = 'contains'
    elif isinstance(operator, (ast.Eq, ast.NotEq)) and _list(a) and _list(b):
        if not (_rich(model, a.element) or _rich(model, b.element)):
            return None
        operators.comparison(plan, node, ('item', index), ast.Eq(), left.root().args[0], right.root().args[0], environment)
        kind = 'equal'
    else:
        return None
    _sites(model)[plan.index, id(node), index] = kind
    model.exceptions.require(node)
    return model.cell(plan, node, 'bool', identity=('list_rich_compare', index))


def _equal(emitter, node, index, item, value):
    """PyObject_RichCompareBool(item, value, Py_EQ) as a Rust bool."""
    from .native_classes import Expression, InstanceType
    identity = 'false'
    if isinstance(item.kind, InstanceType) and item.kind == value.kind:
        identity = 'Rc::ptr_eq(&' + item.code + ',&' + value.code + ')'
    compared = emitter.model.operators.emit_comparison(emitter, node, index, ast.Eq(),
                                                       Expression(item.code + '.clone()', item.kind),
                                                       Expression(value.code + '.clone()', value.kind))
    before, compared = emitter.capture(compared)
    return '(' + identity + '||{' + before + emitter.truth(compared, node) + '})'


def _items(emitter, node, owner, element, body):
    """Loop over live positions: ``body(position, item)`` runs with the item cloned and the borrow released."""
    from .native_classes import Expression
    position, item, data = emitter.fresh(), emitter.fresh(), emitter.fresh()
    pull = ('let ' + item + '={let ' + data + '=' + owner + '.borrow();if ' + position + '>=' + data + '.len(){break;}'
            + data + '[' + position + '].clone()};')
    return position, 'let mut ' + position + '=0_usize;loop{' + pull + body(position, Expression(item, element)) + position + '+=1;}'


def emit_method(emitter, node, method):
    from .native_classes import Expression, shape
    from .call_semantics import normalize_call
    from .native import _string
    name = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if name is None or method.error:
        return None
    setup, receiver = emitter.capture(emitter.expression(node.func.value))
    owner = emitter.fresh()
    setup += 'let ' + owner + '=(' + receiver.code + ').clone();'
    call = method.signature.plan(normalize_call(node), implicit_count=1)
    bound = {}
    for argument, parameter in zip(call.arguments.evaluation_order, call.argument_parameters):
        before, value = emitter.capture(emitter.expression(argument.expression))
        setup += before
        bound[parameter] = value
    needle = bound['value']
    held = emitter.fresh()
    setup += 'let ' + held + '=(' + needle.code + ').clone();'
    needle = Expression(held, needle.kind)
    element = receiver.kind.element
    wanted = emitter.kind(node)
    if name == 'count':
        found = emitter.fresh()
        _, loop = _items(emitter, node, owner, element,
                         lambda position, item: 'if ' + _equal(emitter, node, 'list_search', item, needle) + '{' + found + '+=1;}')
        code = 'let mut ' + found + '=0_usize;' + loop + 'class_from_usize(' + found + ')'
        return Expression('{' + setup + emitter.coerce(Expression('{' + code + '}', 'int'), wanted, node) + '}', wanted)
    label = 'list_search_' + emitter.fresh()
    start, stop = '0_usize', None
    if name == 'index':
        for key in ('start', 'stop'):
            value = bound.get(key)
            if value is None:
                continue
            if value.kind not in {'int', 'bool', 'int_bool'}:
                from .native_classes import ClassUnsupported
                raise ClassUnsupported(node, 'list.index() bounds beside a source __eq__ search need their __index__ conversion; builtin integers are implemented',
                                       types=((key, value.kind),), proof='list.index bound conversion')
            number = emitter.number(value)
            wide = ('{let held=' + number + ';held.to_i128().unwrap_or(if held.is_negative(){i128::MIN}else{i128::MAX})}'
                    if emitter.model.integer == 'bigint' else '((' + number + ') as i128)')
            # list_index_impl: negative bounds count from the end of the list as it is now, clamped at zero.
            bound_name = emitter.fresh()
            setup += ('let ' + bound_name + ':usize={let value=' + wide + ';let size=' + owner + '.borrow().len() as i128;'
                      'let value=if value<0{(value+size).max(0)}else{value};value.min(isize::MAX as i128) as usize};')
            if key == 'start':
                start = bound_name
            else:
                stop = bound_name
    position = emitter.fresh()

    def body(current, item):
        limit = '' if stop is None else 'if ' + current + '>=' + stop + '{break \'' + label + ' None;}'
        skip = 'if ' + current + '<' + start + '{' + current + '+=1;continue;}' if start != '0_usize' else ''
        return skip + limit + 'if ' + _equal(emitter, node, 'list_search', item, needle) + '{break \'' + label + ' Some(' + current + ');}'
    current, loop = _items(emitter, node, owner, element, body)
    search = "'" + label + ':{' + loop + 'None}'
    message = 'ValueError: list.' + name + '(x): x not in list'
    missing = emitter.at('Err::<usize,String>(' + _string(message) + '.to_owned())', node)
    located = 'let ' + position + '=match ' + search + '{Some(value)=>value,None=>' + missing + '};'
    if name == 'index':
        return Expression('{' + setup + located + emitter.coerce(Expression('class_from_usize(' + position + ')', 'int'), wanted, node) + '}', wanted)
    # list_remove deletes through list_ass_slice, which clamps a position past a shrunken list.
    removed = emitter.fresh()
    code = (located + 'let ' + removed + '={let mut data=' + owner + '.borrow_mut();if ' + position + '<data.len(){Some(data.remove('
            + position + '))}else{None}};drop(' + removed + ');')
    return Expression('{' + setup + code + emitter.coerce(Expression('()', 'none'), wanted, node) + '}', wanted)


def emit_compare(operators, emitter, node, index, operator, left, right):
    from .native_classes import Expression
    kind = _sites(emitter.model).get((emitter.plan.index, id(node), index))
    if kind is None:
        return None
    if kind == 'contains':
        owner, needle = emitter.fresh(), emitter.fresh()
        setup = 'let ' + owner + '=(' + right.code + ').clone();let ' + needle + '=(' + left.code + ').clone();'
        value = Expression(needle, left.kind)
        label = 'list_contains_' + emitter.fresh()
        _, loop = _items(emitter, node, owner, right.kind.element,
                         lambda position, item: 'if ' + _equal(emitter, node, ('item', index), item, value) + '{break \'' + label + ' true;}')
        found = "'" + label + ':{' + loop + 'false}'
        code = '!' + found if isinstance(operator, ast.NotIn) else found
        return Expression('{' + setup + code + '}', 'bool')
    first, second, position, x, y, data = (emitter.fresh() for _ in range(6))
    equal = isinstance(operator, ast.Eq)
    setup = 'let ' + first + '=(' + left.code + ').clone();let ' + second + '=(' + right.code + ').clone();'
    sizes = '(' + first + '.borrow().len()' + ('==' if equal else '!=') + second + '.borrow().len())'
    pair = ('let (' + x + ',' + y + ')={let ' + data + '=(' + first + '.borrow(),' + second + '.borrow());if ' + position + '>=' + data + '.0.len()||'
            + position + '>=' + data + '.1.len(){break ' + sizes + ';}(' + data + '.0[' + position + '].clone(),' + data + '.1[' + position + '].clone())};')
    test = _equal(emitter, node, ('item', index), Expression(x, left.kind.element), Expression(y, right.kind.element))
    loop = ('let mut ' + position + '=0_usize;loop{' + pair + 'if !' + test + '{break ' + str(not equal).lower() + ';}' + position + '+=1;}')
    code = ('if ' + first + '.borrow().len()!=' + second + '.borrow().len(){' + str(not equal).lower() + '}else{' + loop + '}')
    return Expression('{' + setup + code + '}', 'bool')
