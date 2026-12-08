"""Builtin numeric conversions that dispatch to source special methods.

int(x), float(x), complex(x), abs(x), round(x[, n]) and math.ceil/floor/trunc(x)
call type(x).__int__/__float__/__complex__/__abs__/__round__/__ceil__/
__floor__/__trunc__ when the source class defines it. int, float and complex
check the result type with CPython's messages; the others return the hook's
result unchanged.
"""
import ast

SLOTS = {'int': '__int__', 'float': '__float__', 'complex': '__complex__', 'abs': '__abs__',
         'round': '__round__', 'ceil': '__ceil__', 'floor': '__floor__', 'trunc': '__trunc__'}
CHECKED = {'int': 'int', 'float': 'float', 'complex': 'complex'}
HOOKS = frozenset(SLOTS.values())


def _sites(model):
    if not hasattr(model, 'numeric_slot_sites'):model.numeric_slot_sites = {}
    return model.numeric_slot_sites


def applies(model, name, kind):
    from .native_instance_calls import defines_slot
    return name in SLOTS and defines_slot(model, kind, SLOTS[name])


def analyze_values_for(model, plan, node, name, value, extras, environment, factory=None):
    """Analyze the hook call for ``value``; returns the result cell."""
    from .native_classes import shape, Environment
    from .native_instance_calls import slot_member
    from .native_aot_callables import analyze_values
    from .call_semantics import Argument, CallArguments
    kind = shape(value)
    member = slot_member(model, kind, SLOTS[name], node)
    inside = Environment(environment)
    arguments = [value] + list(extras)
    callback = analyze_values(model.callable_cells, plan, node, member.function_cell, CallArguments(tuple(Argument(node) for _ in arguments), ()),
                              arguments, [], inside, identity=('numeric_slot', name, kind))
    model.replace_environment(environment, inside)
    _sites(model)[(plan.index, id(node))] = (name, kind, member, callback, len(extras))
    if name in CHECKED:
        return factory(CHECKED[name]) if factory is not None else model.cell(plan, node, CHECKED[name])
    if factory is not None:
        result = factory()
        model.contribute(result, callback.result, node)
        return result
    result = model.cell(plan, node)
    model.contribute(result, callback.result, node)
    return result


def analyze_call(model, plan, node, environment):
    """Builtin int/float/complex/abs/round calls on source instances defining the hook."""
    from .native_classes import shape
    from .references import BuiltinIdentity
    function = node.func
    if not isinstance(function, ast.Name) or function.id not in ('int', 'float', 'complex', 'abs', 'round'):return None
    if node.keywords or not node.args or any(isinstance(argument, ast.Starred) for argument in node.args):return None
    if len(node.args) > (2 if function.id == 'round' else 1):return None
    if model.builtin_identity(plan, function, environment) != BuiltinIdentity(function.id):return None
    value = model.expression(plan, node.args[0], environment)
    if not applies(model, function.id, shape(value)):return None
    extras = [model.expression(plan, argument, environment) for argument in node.args[1:]]
    return analyze_values_for(model, plan, node, function.id, value, extras, environment)


def emit_values_for(emitter, node, value, extras, wanted):
    from .native_classes import Expression, shape
    from .native_module_linking import ClassReferenceType
    from .native_class_binding_contexts import CapturedClassContext
    from .native_aot_callables import emit_values
    from .native_unions import project, union_kind
    from .native_class_builtins import _type_name
    name, kind, member, callback, _ = _sites(emitter.model)[(emitter.plan.index, id(node))]
    owner, reference, held = emitter.fresh(), emitter.fresh(), emitter.fresh()
    setup = 'let ' + owner + '=(' + value.code + ').clone();let ' + reference + '={' + owner + '.borrow().class_definition.clone()};'
    context = Expression(reference, ClassReferenceType(member.owner.index))
    before, function = emitter.capture(emitter.model.class_namespaces.emit_get(emitter, node, context, member))
    arguments = [Expression(owner + '.clone()', kind)] + [Expression('(' + extra.code + ').clone()', extra.kind) for extra in extras]
    outcome = emit_values(emitter, node, callback, function, arguments, [], shape(callback.result), captured_class_context=CapturedClassContext(member, context))
    code = '{' + setup + before + 'let ' + held + '=' + outcome.code + ';'
    if name not in CHECKED:
        return Expression(code + emitter.coerce(Expression(held, outcome.kind), wanted, node) + '}', wanted)
    expected = CHECKED[name]
    owner_name = member.owner.node.name
    def checked(choice, text):
        accepted = {expected} | ({'bool', 'int_bool'} if expected == 'int' else set())
        if choice in accepted:return emitter.coerce(Expression('(' + text + ').clone()', choice), wanted, node)
        actual = _type_name(emitter, Expression('(' + text + ').clone()', choice), node)
        prefix = owner_name + '.' if name == 'float' else ''
        message = 'format!("TypeError: ' + prefix + SLOTS[name] + ' returned non-' + expected + ' (type {})",' + actual + ')'
        return emitter.at('Err::<' + emitter.rust_type(wanted) + ',String>(' + message + ')', node)
    result = project(outcome.kind, held, checked) if union_kind(outcome.kind) else checked(outcome.kind, held)
    return Expression(code + result + '}', wanted)


def emit_call(emitter, node):
    if (emitter.plan.index, id(node)) not in _sites(emitter.model):return None
    if not isinstance(node.func, ast.Name):return None
    before, value = emitter.capture(emitter.expression(node.args[0]))
    extras = []
    for argument in node.args[1:]:
        setup, extra = emitter.capture(emitter.expression(argument));before += setup;extras.append(extra)
    from .native_classes import Expression
    wanted = emitter.kind(node)
    result = emit_values_for(emitter, node, value, extras, wanted)
    return Expression('{' + before + result.code + '}', wanted)
