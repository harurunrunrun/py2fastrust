"""Class-body property accessor replacement at the original definition event."""
import ast
from dataclasses import dataclass

from .native_properties import PropertyType, registry
from .native_types import alternatives


ACCESSORS = {'getter': 0, 'setter': 1, 'deleter': 2}
FIELDS = ('fget', 'fset', 'fdel', 'doc')


def accessor_index(node):
    if len(node.decorator_list) != 1:
        return None
    decorator = node.decorator_list[0]
    if isinstance(decorator, ast.Attribute) and isinstance(decorator.value, ast.Name) and decorator.value.id == node.name:
        return ACCESSORS.get(decorator.attr)
    return None


@dataclass
class Update:
    index: int
    plan: object
    callback: object
    source: object = None
    result: object = None

    def identity(self, kind):
        return ('property_accessor', self.index, kind.record.index)


def capture(model, caller, node, update, environment):
    from .native_classes import ClassUnsupported, shape
    from .native_guard_flow import AnalysisPending

    receiver = node.decorator_list[0].value
    source = model.expression(caller, receiver, environment)
    kind = shape(source)
    if kind is None and not model.final:
        raise AnalysisPending()
    if not all(isinstance(branch, PropertyType) for branch in alternatives(kind)):
        raise ClassUnsupported(receiver, 'same-name property accessor definition requires the preceding binding to be a canonical property',
                               types=(('decorator receiver', kind),), proof='definition-time property accessor replacement')
    update.source = model.flow_copy(source)


def publish(model, plan, node, update):
    from .native_classes import Cell, shape

    properties = registry(model)
    result = Cell()
    for kind in alternatives(shape(update.source)):
        values = list(kind.record.fields)
        values[update.index] = update.callback
        changed = properties.construct(plan, node, values, update.identity(kind))
        model.namespace.contribute(result, changed, node, force=True)
    model.callable_cells.used.add(model.callable_cells.definition(update.plan))
    update.result = result
    return result


def capture_name(model, node):
    return 'class_property_previous_' + str(model.unit.ordinal(node))


def emit_capture(emitter, node):
    original = emitter.expression(node.decorator_list[0].value)
    return 'let ' + capture_name(emitter.model, node) + '=' + original.code + ';'


def emit_replacement(emitter, node, update):
    from .native_classes import Expression, shape
    from .native_unions import project

    model = emitter.model
    source, wanted = shape(update.source), shape(update.result)
    callback = Expression(model.callable_cells.reference_code(emitter, update.plan), shape(update.callback))
    properties = registry(model)

    def replace(kind, code):
        old = '(' + code + ')'
        values = [Expression(old + '.' + name + '.clone()', shape(field))
                  for name, field in zip(FIELDS, kind.record.fields)]
        values[update.index] = callback
        new = properties.emit_construct(emitter, node, values, update.identity(kind),
                                        name=old + '.name.borrow().clone()')
        return emitter.coerce(new, wanted, node)

    return Expression(project(source, capture_name(model, node), replace), wanted)
