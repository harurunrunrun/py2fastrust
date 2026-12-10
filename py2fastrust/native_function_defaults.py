"""Typed default argument state for original module-scope source functions."""

import ast

NAMES = frozenset({'__defaults__', '__kwdefaults__'})
KEYWORD_SLOT = '\0keyword_defaults'


def uses_defaults(unit):
    return any(isinstance(node, ast.Attribute) and node.attr in NAMES
               for node in ast.walk(unit.tree))


def retains_defaults(model, node):
    unit = model.unit
    from .native_function_instances import module_instanced
    if not hasattr(unit, 'binding_for') or node.decorator_list or module_instanced(model,node):
        return False
    if not hasattr(model, 'observes_default_slots'):
        model.observes_default_slots = any(uses_defaults(source) for source in unit.executable_source_units)
    if not model.observes_default_slots:
        return False
    binding = unit.binding_for(node)
    return binding is not None and unit.is_module_scope(binding.scope) and unit.is_module_scope(binding.owner)


def _source(model, node, owner):
    from .native_aot_callables import function_kind
    from .native_classes import ClassUnsupported, shape

    if node.attr not in NAMES or not function_kind(shape(owner)):
        return None
    kind = shape(owner)
    if len(kind.definitions) == 1 and len(kind.targets) == 1:
        definition = kind.definitions[0]
        source = model.callable_cells.plans[definition]
        from .native_function_instances import module_instanced
        if module_instanced(model,source.node):
            raise ClassUnsupported(node,'function '+node.attr+' on a repeatedly published function needs mutable per-instance default reflection',
                                   proof='per-instance function default metadata')
        if isinstance(source.node, ast.FunctionDef) and retains_defaults(model, source.node):
            parameters = source.signature.positional if node.attr == '__defaults__' else source.signature.keyword_only
            names = tuple(name for name in parameters if name in source.default_cells)
            return source, names
    raise ClassUnsupported(node, 'function ' + node.attr + ' requires one plain module-scope source function',
                           types=(('receiver', kind),), proof='unique stored default owner')


def analyze_read(model, plan, node, receiver):
    found = _source(model, node, receiver)
    if found is None:
        return None
    source, names = found
    model.__dict__.setdefault('function_default_reads', {})[plan.index, id(node)] = found
    if not names:
        return model.cell(plan, node, 'none')
    if node.attr == '__kwdefaults__':
        from .native_classes import Cell
        record = model.mappings.record(source, source.node, 'dict', identity='keyword_defaults')
        record.keyword_default_owner = source
        model.mappings.contribute_key(record, Cell('str'), node)
        for name in names:
            model.contribute(record.value, model.flow_copy(source.default_cells[name]), node)
        model.__dict__.setdefault('keyword_default_maps', {})[source.index] = (record, names)
        model.namespace.defaults[source.index, KEYWORD_SLOT] = Cell(record.kind)
        return model.cell(plan, node, record.kind)
    return model.cell(plan, node, 'tuple', tuple(source.default_cells[name] for name in names))


def analyze_write(model, plan, node, receiver, value):
    from .native_classes import ClassUnsupported, shape, tuple_cell
    from .native_guard_flow import AnalysisPending

    found = _source(model, node, receiver)
    if found is None:
        return False
    source, names = found
    if node.attr == '__kwdefaults__':
        raise ClassUnsupported(node, 'replacing the entire __kwdefaults__ mapping needs runtime missing-key and signature binding; indexed updates to existing typed defaults are supported',
                               proof='fixed keyword-only default keys')
    if shape(value) is None and not model.final:
        raise AnalysisPending()
    if not names or not tuple_cell(value) or len(value.root().args) != len(names):
        raise ClassUnsupported(node, 'this __defaults__ replacement changes the number of defaulted parameters; it needs runtime missing-argument binding',
                               types=(('value', shape(value)),), proof='fixed positional default arity')
    for name, field in zip(names, value.root().args):
        default = source.default_cells[name]
        if not model.namespace.contribute(default, field, node, force=True):
            model.contribute(default, field, node)
    model.__dict__.setdefault('positional_default_writes', {})[plan.index, id(node)] = found
    model.remember(plan, node, value)
    return True


def _context(emitter, receiver):
    from .native_callable_carriers import dispatch
    module = dispatch(emitter, receiver.kind, receiver.code, lambda _, payload: payload + '.module.clone()', borrow=True)
    return 'let class_scope=class_scope.with_module(' + module + ');'


def _slot(emitter, source, name):
    return sorted(emitter.model.namespace.defaults).index((source.index, name))


def _keyword_mapping(emitter, source, record):
    from .native_classes import Expression
    code = f'class_default_get_{_slot(emitter, source, KEYWORD_SLOT)}(&class_scope)'
    return Expression(code, record.kind)


def publish_keywords(emitter, source, node):
    from .native_classes import ClassUnsupported, Expression, shape
    from .native import _string

    state = getattr(emitter.model, 'keyword_default_maps', {}).get(source.index)
    if state is None:
        return ''
    record, names = state
    kind = shape(record.value)
    if any(shape(source.default_cells[name]) != kind for name in names):
        raise ClassUnsupported(node, 'keyword defaults need one stable stored value kind; a change in element type needs per-key default inference',
                               types=(('value', kind),), proof='homogeneous typed keyword defaults')
    record.emitted = True
    owner = Expression(emitter.fresh(), record.kind)
    mappings = emitter.model.mappings
    code = f'let {owner.code}={mappings._new(emitter, record)};'
    for name in names:
        value = Expression(f'class_default_get_{_slot(emitter, source, name)}(&class_scope)', kind)
        code += mappings._set(emitter, node, owner, Expression('NativeText::from(' + _string(name) + ')', 'str'), value)
    return code + f'class_scope.globals.borrow_mut().default_{_slot(emitter, source, KEYWORD_SLOT)}=Some({owner.code});'


def read_keyword(emitter, source, name):
    from .native_classes import Expression, shape
    from .native_class_mappings import canonical
    from .native_frame_specialization import source_plan
    from .native import _string

    source = source_plan(source)
    state = getattr(emitter.model, 'keyword_default_maps', {}).get(source.index)
    if state is None or name not in state[1]:
        return None
    record, _ = state
    mapping = _keyword_mapping(emitter, source, record)
    key = canonical(emitter, Expression('NativeText::from(' + _string(name) + ')', 'str'))
    code = '{let owner=' + mapping.code + ';let value=owner.borrow().get(&' + key + ').cloned();value.expect("validated keyword default")}'
    return Expression(code, shape(source.default_cells[name]))


def check_removal(node, kinds):
    from .native_class_mappings import mapping_kind
    from .native_classes import ClassUnsupported

    if any(mapping_kind(kind) and hasattr(kind.record, 'keyword_default_owner') for kind in kinds):
        raise ClassUnsupported(node, 'removing keyword defaults needs runtime binding for missing keyword-only arguments',
                               proof='fixed keyword-only default keys')


def emit_read(emitter, node):
    from .native_class_globals import default_read
    from .native_classes import Expression

    record = getattr(emitter.model, 'function_default_reads', {}).get((emitter.plan.index, id(node)))
    if record is None:
        return None
    source, names = record
    before, receiver = emitter.capture(emitter.expression(node.value))
    if not names:
        return Expression('{' + before + 'let _=' + receiver.code + ';()}', 'none')
    if node.attr == '__kwdefaults__':
        mapping, _ = emitter.model.keyword_default_maps[source.index]
        value = _keyword_mapping(emitter, source, mapping)
        return Expression('{' + before + _context(emitter, receiver) + value.code + '}', value.kind)
    values = ''.join(default_read(emitter, source, name).code + ',' for name in names)
    return Expression('{' + before + _context(emitter, receiver) + '(' + values + ')}', emitter.kind(node))


def write_reference(emitter, node):
    record = getattr(emitter.model, 'positional_default_writes', {}).get((emitter.plan.index, id(node)))
    if record is None:
        return None
    before, receiver = emitter.capture(emitter.expression(node.value))
    return before, ('positional_defaults', receiver, record)


def emit_write(emitter, node, reference, value):
    from .native_classes import Expression, shape
    from .native_types import tuple_field

    _, receiver, (source, names) = reference
    fields = sorted(emitter.model.namespace.defaults)
    before, captured = emitter.capture(value)
    assignments=[]
    for index, name in enumerate(names):
        slot = fields.index((source.index, name))
        item = Expression(tuple_field(captured.code, index) + '.clone()', captured.kind.fields[index])
        assignments.append(f'class_scope.globals.borrow_mut().default_{slot}=Some('
                           + emitter.coerce(item, shape(source.default_cells[name]), node) + ');')
    return '{' + before + _context(emitter, receiver) + ''.join(assignments) + '};'
