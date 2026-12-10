"""Evaluate and apply ordinary decorators using original typed source calls."""
from dataclasses import dataclass, field

from .call_semantics import Argument, CallArguments


@dataclass
class Decoration:
    expressions: list = field(default_factory=list)
    defaults: list = field(default_factory=list)
    applications: list = field(default_factory=list)
    abrupt: bool = False


def module_scope(unit, node):
    return unit.scopes[unit.nodes[unit.ordinal(node)].scope].kind == 'module'


def prepare(model, caller, plan, environment):
    from .native_abrupt_values import empty, mark
    from .native_function_cache import cached

    sites = getattr(model, 'source_decorator_sites', None)
    if sites is None:
        sites = model.source_decorator_sites = {}
    key = caller.index, id(plan.node)
    if cached(model, plan) is not None:
        sites.pop(key, None)
        return None
    record = sites[key] = Decoration()
    for expression in plan.node.decorator_list:
        value = model.expression(caller, expression, environment)
        record.expressions.append((expression, value))
        if empty(value):
            record.abrupt = True
            mark(model)
            break
    return record


def apply(model, caller, plan, record, value, environment):
    from .native_abrupt_values import empty, mark
    from .native_aot_callables import analyze_values

    for index, (expression, decorator) in reversed(list(enumerate(record.expressions))):
        arguments = CallArguments((Argument(plan.node),), ())
        call = analyze_values(model.callable_cells, caller, expression, decorator, arguments, [value], [],
                              environment, identity=('source_decorator', id(plan.node), index))
        record.applications.append((index, expression, call))
        value = call.result
        if empty(value):
            record.abrupt = True
            mark(model)
            break
    return value


def site(emitter, node):
    return getattr(emitter.model, 'source_decorator_sites', {}).get((emitter.plan.index, id(node)))


def capture(emitter, record):
    code = ''
    values = []
    for expression, _ in record.expressions:
        before, value = emitter.capture(emitter.expression(expression))
        code += before
        values.append(value)
    return code, values


def emit_application(emitter, node, plan, record, decorators):
    from .native_aot_callables import AotFunctionType, emit_values
    from .native_classes import Expression, shape

    provider = emitter.model.callable_cells
    definition = provider.definition(plan)
    code, value = emitter.capture(Expression(provider.reference_code(emitter, plan), AotFunctionType((definition,))))
    for index, expression, call in record.applications:
        before, value = emitter.capture(emit_values(emitter, expression, call, decorators[index], [value], [], shape(call.result)))
        code += before
    if record.abrupt:return code
    namespace = emitter.model.namespace
    name = emitter.model.definition_name(node)
    index = namespace.index(name)
    stored = emitter.coerce(value, shape(namespace.cells[name]), node)
    return code + f'class_scope.globals.borrow_mut().value_{index}=Some({stored});'
