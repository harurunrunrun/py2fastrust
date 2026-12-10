"""Retain a typed display callback until a native SystemExit is displayed."""
from dataclasses import dataclass

from .native_classes import FunctionPlan


class ExitDisplayPlan(FunctionPlan):
    _native_exit_display = True

    @property
    def scope(self):
        return '<SystemExit display>'


@dataclass
class Display:
    node: object
    payload: object
    plan: object
    normalize_tuple: bool
    kinds: tuple = ()


def payload_kinds(kind, normalize_tuple):
    from .native_types import TupleType, TupleSequenceType, alternatives

    for choice in alternatives(kind):
        if normalize_tuple and isinstance(choice, TupleType) and len(choice.fields) == 1:
            yield from alternatives(choice.fields[0])
        else:
            yield choice
            if normalize_tuple and isinstance(choice, TupleSequenceType):
                yield from alternatives(choice.element)


def _display_kinds(model, payload, normalize_tuple):
    from .native_classes import shape
    from .native_source_display import contains
    return tuple(dict.fromkeys(kind for kind in payload_kinds(shape(payload), normalize_tuple) if contains(model, kind)))


def register(model, parent, node, identity, payload):
    from .native_classes import Cell
    from .native_module_calls import BuiltinRef

    normalize_tuple = isinstance(identity, BuiltinRef)
    kinds = _display_kinds(model, payload, normalize_tuple)
    if not kinds:
        return
    records = model.__dict__.setdefault('native_exit_displays', {})
    key = parent.index, id(node), identity
    record = records.get(key)
    if record is None:
        unit = model.unit
        origin = unit.original_unit(node) if hasattr(unit, 'original_unit') else unit
        deferred = ExitDisplayPlan(origin.tree, len(model.plans), reachable=True,
            source_unit=parent.source_unit, module_name=parent.module_name)
        deferred.result = Cell('none')
        record = Display(node, payload, deferred, normalize_tuple, kinds)
        deferred.exit_display = record
        model.plans.append(deferred)
        records[key] = record
    else:
        record.payload, record.kinds = payload, kinds


def analyze_body(model, plan):
    from .native_classes import Environment
    from .native_source_display import analyze

    record = plan.exit_display
    # Cleanup can initialize or replace module names after the exit call.
    # Keep all possible producers here and test namespace presence at display time.
    plan.global_names = set(model.global_symbols)
    plan.global_names.update(binding.name for binding in model.iter_bindings() if model.module_owner(binding.owner))
    plan.visible_definitions = set(model.functions)
    future = Environment(model.global_symbols, definite=())
    record.kinds = _display_kinds(model, record.payload, record.normalize_tuple)
    for kind in record.kinds:
        analyze(model, plan, record.node, model.cell_for_kind(kind), Environment(future))


def _helper(record, kind):
    return 'class_exit_display_' + str(record.plan.index) + '_' + str(record.kinds.index(kind))


def generate(emitter):
    from .native_classes import Expression
    from .native_class_calls import entry_result

    record = emitter.plan.exit_display
    synchronous = entry_result(emitter.model, emitter.plan)
    parts = []
    for kind in record.kinds:
        shown = emitter.show(Expression('payload', kind), record.node)
        parameters = 'class_scope:ClassScope,payload:' + emitter.rust_type(kind)
        result = 'ClassResult<String>' if synchronous else 'ClassFuture<String>'
        body = 'Ok(' + shown + ')'
        if not synchronous:
            body = 'Box::pin(async move{' + body + '})'
        parts.append('fn ' + _helper(record, kind) + '(' + parameters + ')->' + result + '{' + body + '}')
    return '\n'.join(parts)


def renderer(emitter, node, identity, payload, kind):
    from .native_classes import Expression
    from .native_class_calls import entry_result

    record = getattr(emitter.model, 'native_exit_displays', {}).get((emitter.plan.index, id(node), identity))
    if record is None or kind not in record.kinds:
        return '', 'Rc::new(move||Ok(' + emitter.show(Expression(payload, kind), node) + '))'
    emitter.model.native_exit_source_display = True
    scope = emitter.fresh()
    invocation = _helper(record, kind) + '(' + scope + '.clone(),' + payload + '.clone())'
    if not entry_result(emitter.model, record.plan):
        invocation = 'class_execute(' + scope + '.clone(),' + invocation + ')'
    body = ('let result=' + invocation + ';class_stderr_flush(&' + scope + ');result')
    return 'let ' + scope + '=class_scope.clone();', 'Rc::new(move||{' + body + '})'
