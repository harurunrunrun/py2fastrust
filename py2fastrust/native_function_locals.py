"""Independent typed snapshots of optimized function locals."""
import ast
from types import CodeType

from .native_types import EmptyType, alternatives


def _layout(model, plan, site):
    from .native_classes import ClassUnsupported

    unit = plan.source_unit
    if (unit is None or not isinstance(plan.node, ast.FunctionDef) or plan.class_body is not None
            or getattr(plan, 'source_generator', None) is not None
            or model.unit.nodes[model.unit.ordinal(site)].scope != model.lexical.scope(plan)):
        raise ClassUnsupported(site, 'locals() requires the storage of the current optimized source function; this scope has no native locals snapshot adapter', proof='optimized function locals scope')
    layouts = model.__dict__.setdefault('function_locals_layouts', {})
    if unit.name not in layouts:
        found = {}
        pending = [compile(unit.source, unit.filename, 'exec', dont_inherit=True)]
        while pending:
            code = pending.pop()
            found[code.co_name, code.co_firstlineno] = code
            pending.extend(value for value in code.co_consts if isinstance(value, CodeType))
        layouts[unit.name] = found
    function = plan.node
    first_line = min([function.lineno, *(decorator.lineno for decorator in function.decorator_list)])
    code = layouts[unit.name].get((function.name, first_line))
    if code is None or code.co_freevars:
        raise ClassUnsupported(site, 'locals() for this function needs captured or unavailable compiler locals metadata', proof='optimized function locals binding layout')
    return tuple(dict.fromkeys(code.co_varnames + code.co_cellvars))


def analyze(model, plan, node, environment, factory):
    from .native_classes import Cell, ClassUnsupported, domain, shape
    from .native_guard_flow import AnalysisPending

    names = _layout(model, plan, node)
    scope = model.lexical.scope(plan)
    lexical = model.lexical.environments.get(scope)
    record = model.mappings.record(plan, node, 'dict', 'locals_snapshot')
    model.mappings.contribute_key(record, Cell('str'), node)
    entries = []
    for name in names:
        if lexical is not None and name in lexical.fields:
            raise ClassUnsupported(node, f'locals() needs an alias-preserving snapshot of captured binding {name!r}', proof='optional lexical-cell snapshot load')
        value = environment.get(name)
        if value is None:continue
        kind = shape(value)
        if kind is None:
            if not model.final:raise AnalysisPending()
            raise ClassUnsupported(node, f'locals() cannot determine the value representation of binding {name!r}', proof='typed locals snapshot value')
        if isinstance(kind, EmptyType):continue
        if domain(kind) not in model.DATA or (scope, name) in model.lexical.definitions:
            raise ClassUnsupported(node, f'locals() cannot snapshot binding {name!r} with its current storage representation', types=(('value', kind),), proof='typed locals snapshot value')
        model.contribute(record.value, value, node)
        entries.append((name, value))
    model.__dict__.setdefault('function_locals_sites', {})[plan.index, id(node)] = entries
    return factory(record.kind)


def emit(emitter, node, wanted, raw_kind):
    from .native import _string
    from .native_classes import ClassUnsupported, Expression, shape
    from .native_local_storage import rust_type as local_type
    from .native_primitive_parameter_places import slot_required
    from .native_unions import project

    mappings = emitter.model.mappings
    raw_kind.record.emitted = True
    owner = Expression(emitter.fresh(), raw_kind)
    code = f'let {owner.code}={mappings._new(emitter, raw_kind.record)};'
    for name, value in emitter.model.function_locals_sites[emitter.plan.index, id(node)]:
        choices = alternatives(shape(value))
        if 'int_bool' in choices:choices += ('int', 'bool')
        key = Expression('NativeText::from(' + _string(name) + ')', 'str')
        choices_found = False
        for (stored_name, stored_kind), slot in list(emitter.slots.items()):
            if stored_name != name or not any(part in choices for part in alternatives(stored_kind)):continue
            if not slot_required(emitter, name, stored_kind) or local_type(emitter, name, stored_kind) != emitter.rust_type(stored_kind):
                raise ClassUnsupported(node, f'locals() needs a snapshot load for the optimized storage of {name!r}', proof='optional optimized local storage load')
            choices_found = True
            item = emitter.fresh()

            def insert(kind, text):
                if kind not in choices:return '()'
                return '{' + mappings.emit_store(emitter, node, owner, key, Expression(text, kind)) + '}'

            code += f'if let Some({item})={slot}.as_ref(){{' + project(stored_kind, f'(*{item})', insert) + ';}'
        if not choices_found:
            raise ClassUnsupported(node, f'locals() cannot identify the active local slot for {name!r}', proof='optional optimized local storage load')
    return emitter.encoded('{' + code + owner.code + '}', raw_kind, wanted, node)
