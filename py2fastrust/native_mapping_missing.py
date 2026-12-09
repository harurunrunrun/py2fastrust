"""Explicit ``__missing__`` calls on Counter and defaultdict (Lib/collections/__init__.py, Modules/_collectionsmodule.c).

``Counter.__missing__(key)`` returns 0 and leaves the mapping unchanged.
``defaultdict.__missing__(key)`` raises KeyError(key) when default_factory is
None; otherwise it calls the factory and stores the result with
PyDict_SetDefaultRef, so a present key keeps (and returns) its value.
"""
import ast


def _sites(model):
    return model.__dict__.setdefault('mapping_missing_calls', {})


def analyze(mappings, plan, node, receiver, arguments, keywords, environment):
    from .native_classes import shape, Cell
    from .native_class_mappings import mapping_kind
    from .native_types import alternatives
    if getattr(node.func, 'attr', None) != '__missing__':
        return None
    kinds = alternatives(shape(receiver))
    if len(kinds) != 1 or not mapping_kind(kinds[0]) or kinds[0].record.flavor not in {'Counter', 'defaultdict'}:
        return None
    if keywords or len(arguments) != 1 or any(isinstance(value, ast.Starred) for value in node.args):
        return None
    kind = kinds[0]
    model = mappings.model
    _sites(model)[plan.index, id(node)] = kind.record.flavor
    if kind.record.flavor == 'Counter':
        return model.cell(plan, node, 'int')
    record = kind.record
    mappings.contribute_key(record, arguments[0], node)
    mappings.defaultdicts.analyze_get(plan, node, record, arguments[0], environment)
    result = Cell()
    model.contribute(result, record.value, node)
    return model.remember(plan, node, result)


def emit(emitter, node):
    from .native_classes import Expression
    flavor = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if flavor is None:
        return None
    setup, owner = emitter.capture(emitter.expression(node.func.value))
    before, key = emitter.capture(emitter.expression(node.args[0]))
    setup += before
    wanted = emitter.kind(node)
    if flavor == 'Counter':
        code = emitter.coerce(Expression(emitter.literal(0), 'int', 0), wanted, node)
    else:
        code = emitter.model.mappings.defaultdicts.missing(emitter, node, owner, key, wanted)
    return Expression('{' + setup + code + '}', wanted)
