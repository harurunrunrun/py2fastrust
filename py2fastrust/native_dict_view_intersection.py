"""CPython 3.14 intersection of dictionary views and builtin set operands."""

import ast

from .native_mapping_views import view_kind
from .native_types import alternatives


def _set(kind):
    from .native_class_mappings import mapping_kind

    return mapping_kind(kind) and kind.record.flavor in ('set', 'frozenset')


def _view(kind):
    return view_kind(kind) and kind.record.mode in ('keys', 'items')


def analyze(model, plan, node, operator, left, right, identity):
    from .native_classes import ClassUnsupported, shape

    if not isinstance(operator, ast.BitAnd):
        return None
    first, second = alternatives(shape(left)), alternatives(shape(right))
    if not any(_view(kind) for kind in first + second):
        return None
    if not model.final and (None in first or None in second):
        return model.cell(plan, node, identity=identity)
    if not (all(_view(kind) or _set(kind) for kind in first + second)
            and (all(map(_view, first)) or all(map(_view, second)))):
        raise ClassUnsupported(node, 'dictionary-view intersection needs keys/items views or builtin set operands',
                               types=(('left', shape(left)), ('right', shape(right))),
                               proof='typed dictionary-view intersection operands')
    record = model.mappings.record(plan, node, 'set', 'dict_view_intersection', identity=identity)
    for kind in first + second:
        element = kind.record.element if _view(kind) else kind.record.key
        model.mappings.contribute_key(record, element, node)
    return model.cell(plan, node, record.kind, identity=identity)


def emit(emitter, operator, left, right, node, wanted, identity):
    from .native_classes import Expression
    from .native_unions import project

    if not isinstance(operator, ast.BitAnd):
        return None
    key = (emitter.plan.index, id(node), 'set', 'set')
    if identity is not None:
        key = (*key, identity)
    record = emitter.model.mappings.sites.get(key)
    if record is None or record.operation != 'dict_view_intersection':
        return None
    result = record.kind
    output = project(left.kind, left.code,
                     lambda kind, value: project(right.kind, right.code,
                                                lambda other, text: _binary(
                                                    emitter, node, Expression(value, kind),
                                                    Expression(text, other), result)))
    return Expression(emitter.coerce(Expression(output, result), wanted, node), wanted)


def _binary(emitter, node, left, right, result):
    from .native_classes import Expression

    # The reflected operator puts the view first. An exact set is probed when
    # at least as large as the view. Between views, CPython probes the larger.
    if not _view(left.kind):
        left, right = right, left
    owner = Expression(emitter.fresh(), result)
    sets = emitter.model.mappings.cpython_sets
    views = emitter.model.mappings.views
    normal = _scan(emitter, node, right, left, owner)
    if _view(right.kind):
        swap = views.length(emitter, right) + '>' + views.length(emitter, left)
    elif right.kind.record.flavor == 'set':
        swap = views.length(emitter, left) + '<=(' + right.code + ').borrow().len()'
    else:
        swap = None
    code = normal if swap is None else ('if ' + swap + _scan(emitter, node, left, right, owner) + 'else' + normal)
    return '{let ' + owner.code + '=' + sets.new(emitter, result.record) + ';' + code + owner.code + '}'


def _scan(emitter, node, source, lookup, owner):
    from .native_classes import Expression, shape
    from .native_unions import project

    mappings = emitter.model.mappings
    views = mappings.views
    sets = mappings.cpython_sets

    def insert_if(element):
        value = Expression(emitter.fresh(), element.kind)
        contains = (views.contains(emitter, node, value, lookup) if _view(lookup.kind)
                    else sets.query(emitter, node, lookup, value))
        return 'let ' + value.code + '=' + element.code + ';if ' + contains + '{' + sets.insert(emitter, node, owner, value) + '}'

    held, loan, key = (emitter.fresh() for _ in range(3))
    if not _view(source.kind):
        element = Expression(key + '.clone()', shape(source.kind.record.key))
        return ('{let ' + loan + '=(' + source.code + ').borrow();'
                'for (' + key + ',_,_)in ' + loan + '.entries(){' + insert_if(element) + '}}')

    def entries(kind, text):
        item = emitter.fresh()
        element = views.project(emitter, kind, source.kind.record.mode, key, item)
        return ('{let ' + held + '=(' + text + ').clone();let ' + loan + '=' + held + '.borrow();'
                'for (' + key + ',' + item + ')in ' + loan + '.entries.iter(){' + insert_if(element) + '}}')

    return '{' + project(shape(source.kind.record.source), '(' + source.code + ').source', entries) + '}'
