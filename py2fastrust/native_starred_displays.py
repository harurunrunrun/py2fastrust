"""``*iterable`` items inside list displays.

``[a, *xs, b]`` evaluates its elements left to right and extends the new list
with every item of each starred operand at its position. Lists, fixed tuples
and variable-length tuples are read in place; their item kinds join the list's
element kind. Other iterables and generators are consumed through their
iterator, in order.
"""
import ast

SOURCES = frozenset({'list', 'tuple', 'tuple_sequence'})


def _source_tag(cell):
    root = cell.root()
    if getattr(root.tag, '_native_tuple_record', False):return 'tuple'
    return root.tag


def analyze(model, plan, node, result, environment):
    from .native_classes import ClassUnsupported
    element = result.root().args[0]
    for value in node.elts:
        if isinstance(value, ast.Starred):
            source = model.expression(plan, value.value, environment)
            tag = _source_tag(source)
            if tag is None and not model.final:continue
            if tag not in SOURCES:
                model.contribute(element, _iterated(model, plan, value, source, environment), value)
                continue
            model.contribute(element, model.item(source, value), value)
        else:
            model.contribute(element, model.expression(plan, value, environment), value)
    return result


def _sites(model):
    return model.__dict__.setdefault('starred_display_sources', {})


def _iterated(model, plan, value, source, environment):
    """Any other iterable is consumed through its iterator, in order."""
    from .native_classes import Cell, shape
    from .native_immediate_generators import GeneratorType
    if isinstance(shape(source), GeneratorType):
        _sites(model)[(plan.index, id(value))] = shape(source)
        return model.generators.demand(plan, value, source, environment)
    kind = model.iterators.source(plan, value, source, ('starred_display', id(value)), environment=environment)
    _sites(model)[(plan.index, id(value))] = kind
    return model.iterators.demand(plan, value, Cell(kind), environment)


def _emit_iterated(emitter, value, source, values, element):
    from .native_classes import Expression
    from .native_immediate_generators import GeneratorType
    from .native_types import EmptyType
    kind = _sites(emitter.model)[(emitter.plan.index, id(value))]

    def push(e, item):
        if isinstance(item.kind, EmptyType):return 'match ' + item.code + '{};'
        return values + '.push(' + e.coerce(item, element, value) + ');'

    if isinstance(kind, GeneratorType):
        return emitter.model.generators.consume(emitter, value, 'list', source, [], {}, 'none', append_item=push).code + ';'
    iterator = emitter.model.iterators.construct(emitter, value, source, kind=kind)
    setup, iterator = emitter.capture(iterator)
    pulled = emitter.model.iterators.pull(emitter, value, iterator)
    item = emitter.fresh()
    return setup + 'while let Some(' + item + ')=(' + pulled.code + '){' + push(emitter, Expression(item, pulled.kind)) + '}'


def emit(emitter, node, wanted):
    from .native_classes import Expression, ClassUnsupported, domain
    from .native_types import TupleType, NamedTupleType
    element = wanted.element
    values, item = emitter.fresh(), emitter.fresh()
    code = '{let mut ' + values + '=Vec::<' + emitter.rust_type(element) + '>::new();'
    for value in node.elts:
        if not isinstance(value, ast.Starred):
            code += values + '.push(' + emitter.coerce(emitter.expression(value), element, value) + ');'
            continue
        setup, source = emitter.capture(emitter.expression(value.value))
        code += setup
        kind = source.kind
        tag = domain(kind)
        if isinstance(kind, (TupleType, NamedTupleType)):
            for index, field in enumerate(kind.fields):
                code += values + '.push(' + emitter.coerce(Expression(f'{source.code}.{index}.clone()', field), element, value) + ');'
        elif tag == 'list':
            converted = emitter.coerce(Expression(item + '.clone()', kind.element), element, value)
            code += f'for {item} in {source.code}.borrow().iter(){{{values}.push({converted});}}'
        elif tag == 'tuple_sequence':
            converted = emitter.coerce(Expression(item + '.clone()', kind.element), element, value)
            code += f'for {item} in {source.code}.as_slice().iter(){{{values}.push({converted});}}'
        elif (emitter.plan.index, id(value)) in _sites(emitter.model):
            code += _emit_iterated(emitter, value, source, values, element)
        else:
            raise ClassUnsupported(value)
    return Expression(code + 'class_list(' + values + ')}', wanted)


def analyze_tuple(model, plan, node, environment):
    """``(a, *t, b)``: BUILD_LIST, LIST_EXTEND, then a tuple of the collected items.

    Fixed tuples splice their fields, so a display of fixed parts is itself a
    fixed tuple; any other starred iterable makes a variable-length tuple.
    """
    from .native_classes import Cell, shape
    from .native_types import TupleType
    parts, fixed = [], True
    for value in node.elts:
        if not isinstance(value, ast.Starred):
            parts.append(model.expression(plan, value, environment))
            continue
        source = model.expression(plan, value.value, environment)
        kind = shape(source)
        if kind is None and not model.final:return model.cell(plan, node)
        if isinstance(kind, TupleType) and source.root().tag == 'tuple':
            parts.extend(source.root().args)
        else:
            fixed = False
            parts.append(None)
    if fixed:
        _sites(model)[(plan.index, id(node))] = 'fixed'
        return model.cell(plan, node, 'tuple', tuple(parts))
    element = Cell()
    for value in node.elts:
        if not isinstance(value, ast.Starred):
            model.contribute(element, model.expression(plan, value, environment), value)
            continue
        source = model.expression(plan, value.value, environment)
        if _source_tag(source) in SOURCES:model.contribute(element, model.item(source, value), value)
        else:model.contribute(element, _iterated(model, plan, value, source, environment), value)
    _sites(model)[(plan.index, id(node))] = 'sequence'
    model.materialized_tuple = True
    return model.cell(plan, node, 'tuple_sequence', (element,))


def emit_tuple(emitter, node, raw, wanted):
    from .native_classes import Expression
    from .native_types import ListType, tuple_code
    if _sites(emitter.model).get((emitter.plan.index, id(node))) == 'sequence':
        listed = emit(emitter, node, ListType(raw.element))
        held = emitter.fresh()
        code = '{let ' + held + '=' + listed.code + ';let items=' + held + '.borrow().clone();NativeTuple::from_vec(items)}'
        return emitter.encoded(code, raw, wanted, node)
    setup, values, position = '', [], 0
    for value in node.elts:
        if not isinstance(value, ast.Starred):
            before, item = emitter.capture(emitter.expression(value))
            held = emitter.fresh()
            setup += before + 'let ' + held + '=' + emitter.coerce(item, raw.fields[position], value) + ';'
            values.append(held);position += 1
            continue
        before, source = emitter.capture(emitter.expression(value.value))
        held = emitter.fresh()
        setup += before + 'let ' + held + '=' + source.code + ';'
        for index, field in enumerate(source.kind.fields):
            values.append(emitter.coerce(Expression(f'{held}.{index}.clone()', field), raw.fields[position], value));position += 1
    return emitter.encoded('{' + setup + tuple_code(values) + '}', raw, wanted, node)
