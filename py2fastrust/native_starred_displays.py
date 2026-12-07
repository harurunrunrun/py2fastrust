"""``*iterable`` items inside list displays.

``[a, *xs, b]`` evaluates its elements left to right and extends the new list
with every item of each starred operand at its position. Lists, fixed tuples
and variable-length tuples are read in place; their item kinds join the list's
element kind. Other iterable kinds keep the positioned diagnostic.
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
                raise ClassUnsupported(value, 'a starred list display item needs this iterable kind expanded in order; only lists and tuples are expanded natively', proof='ordered starred iteration')
            model.contribute(element, model.item(source, value), value)
        else:
            model.contribute(element, model.expression(plan, value, environment), value)
    return result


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
        else:
            raise ClassUnsupported(value)
    return Expression(code + 'class_list(' + values + ')}', wanted)
