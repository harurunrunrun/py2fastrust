"""Generated NamedTuple helpers using the original typed record payload."""

from dataclasses import dataclass
from types import SimpleNamespace

from .call_semantics import CallBindingError, FunctionSignature, normalize_call
from .native_types import EMPTY, EmptyType, NamedTupleType, TupleType, tuple_code, tuple_field


SIGNATURES = {
    '_replace': FunctionSignature(('self',), frozenset({'self'}), (), variadic_keyword='kwds'),
    '_asdict': FunctionSignature.declaration(('self',)),
    '_make': FunctionSignature.declaration(('cls', 'iterable')),
}


@dataclass
class HelperCall:
    record: object
    error: str | None = None
    mapping: object = None
    iterator: object = None
    item: object = None


def _record(model, kind, name):
    from .native_module_linking import ClassReferenceType

    if isinstance(kind, NamedTupleType):
        return kind.record
    if isinstance(kind, ClassReferenceType) and name == '_make':
        return model.class_namespaces.named_tuples.records.get(kind.definition)
    return None


def _error_length(record, length):
    return f'TypeError: Expected {len(record.names)} arguments, got {length}'


def _signature_error(record, name, signature, call):
    from .native_aot_callables import binding_error

    try:
        signature.plan(call, implicit_count=1, allow_variadic=True)
    except CallBindingError as error:
        owner = record.owner.node
        target = SimpleNamespace(signature=signature, node=owner, qualified_name=f'{owner.name}.{name}')
        return binding_error(target, call, error, implicit_count=1)
    return None


def replacement_error(record, keywords):
    invalid = [name for name in keywords if name not in record.names]
    return f'TypeError: Got unexpected field names: {invalid!r}' if invalid else None


def replacement_fields(record, fields, keywords):
    updates = dict(keywords)
    return [updates.get(name, field) for name, field in zip(record.names, fields)]


def replace_value(emitter, node, owner, keywords):
    from .native_classes import Expression

    record = owner.kind.record
    fields = replacement_fields(record, (_field(owner,index) for index in range(len(record.names))), keywords)
    kind = record.kind()
    return Expression(_tuple(emitter,node,fields,kind),kind)


def analyze(model, plan, node, receiver, environment):
    from .native_abrupt_values import bottom, empty
    from .native_classes import Cell, ClassUnsupported, shape, tuple_cell

    name = node.func.attr
    signature = SIGNATURES.get(name)
    if signature is None or not hasattr(model, 'class_namespaces'):
        return None
    sites = model.__dict__.setdefault('named_tuple_helper_calls', {})
    key = plan.index, id(node)
    sites.pop(key, None)
    record = _record(model, shape(receiver), name)
    if record is None:
        return None
    try:
        invocation = normalize_call(node)
    except CallBindingError as error:
        raise ClassUnsupported(node, str(error), proof='generated NamedTuple helper argument binding') from None
    site = sites[key] = HelperCall(record)
    arguments = []
    for argument in invocation.evaluation_order:
        value = model.expression(plan, argument.expression, environment)
        arguments.append(value)
        if empty(value):
            return bottom(model, plan, node)
    error = _signature_error(record, name, signature, invocation)
    if error is None and name == '_replace':
        error = replacement_error(record,(keyword.name for keyword in invocation.keywords))
    if error is None and name == '_make':
        kind = shape(arguments[0])
        if isinstance(kind, TupleType) and len(kind.fields) != len(record.names):
            error = _error_length(record, len(kind.fields))
    if error is not None:
        site.error = error
        model.exceptions.require(node)
        return bottom(model, plan, node)

    if name == '_asdict':
        mappings = model.mappings
        mapping = site.mapping = mappings.record(plan, node, 'dict', 'named_tuple_asdict')
        if record.names:
            mappings.contribute_key(mapping, Cell('str'), node)
        for field in receiver.root().args:
            model.contribute(mapping.value, field, node)
        return model.cell(plan, node, mapping.kind)

    if name == '_replace':
        fields = replacement_fields(record,receiver.root().args,
                                    zip((keyword.name for keyword in invocation.keywords),arguments))
    elif tuple_cell(arguments[0]):
        fields = arguments[0].root().args
    else:
        source = arguments[0]
        site.iterator = model.iterators.source(plan, node, source, ('named_tuple_make', record.owner.index),
                                               environment=environment)
        site.item = model.iterators.demand(plan, node, Cell(site.iterator), environment)
        model.exceptions.require(node)
        if record.names and isinstance(shape(site.item), EmptyType):
            return bottom(model, plan, node)
        fields = (site.item,) * len(record.names)
    for destination, value in zip(record.cells, fields):
        model.contribute(destination, value, node)
    return model.cell(plan, node, record.tag, record.cells)


def _field(owner, index):
    from .native_classes import Expression

    return Expression(tuple_field(owner.code, index) + '.clone()', owner.kind.fields[index])


def _tuple(emitter, node, fields, kind):
    return tuple_code(emitter.coerce(field, expected, node) for field, expected in zip(fields, kind.fields))


def _fail(emitter, node, wanted, message):
    from .native_class_builtins import _error

    return _error(emitter, node, wanted, message).code


def _asdict(emitter, node, site, owner):
    from .native import _string
    from .native_classes import Expression

    record = site.mapping
    record.emitted = True
    mappings = emitter.model.mappings
    target = Expression(emitter.fresh(), record.kind)
    code = f'let {target.code}={mappings._new(emitter, record)};'
    for index, name in enumerate(site.record.names):
        key = Expression('NativeText::from(' + _string(name) + ')', 'str')
        code += mappings._set(emitter, node, target, key, _field(owner, index))
    return '{' + code + target.code + '}'


def _make_from_iterator(emitter, node, site, source, wanted):
    from .native import _string
    from .native_classes import Expression

    iterators = emitter.model.iterators
    required = len(site.record.names)
    setup, cursor = emitter.capture(iterators.construct(emitter, node, source, kind=site.iterator))
    pulled = iterators.pull(emitter, node, cursor)
    count, items, value = (emitter.fresh() for _ in range(3))
    keep = ''
    if required and not isinstance(pulled.kind, EmptyType):
        setup += f'let mut {items}:[Option<{emitter.rust_type(pulled.kind)}>;{required}]=std::array::from_fn(|_|None);'
        keep = f'if {count}<{required}{{{items}[{count}]=Some({value});}}'
    advance = emitter.at(f'{count}.checked_add(1).ok_or_else(||"OverflowError: tuple length overflow".to_owned())', node)
    setup += (f'let mut {count}=0_usize;while let Some({value})=({pulled.code}){{'
              + keep + f'{count}={advance};}}')
    message = 'format!(' + _string(_error_length(site.record, '{}')) + f',{count})'
    failure = _fail(emitter, node, wanted, message)
    if isinstance(wanted, EmptyType):
        return '{' + setup + failure + '}'
    fields = (Expression(f'{items}[{index}].take().unwrap()', pulled.kind) for index in range(required))
    kind = site.record.kind()
    code = _tuple(emitter, node, fields, kind)
    selected = emitter.coerce(Expression(code, kind), wanted, node)
    return '{' + setup + f'if {count}!={required}{{{failure}}}else{{{selected}}}' + '}'


def emit(emitter, node):
    from .native import _string
    from .native_classes import Expression

    site = getattr(emitter.model, 'named_tuple_helper_calls', {}).get((emitter.plan.index, id(node)))
    if site is None:
        return None
    wanted = emitter.kind(node)
    setup, owner = emitter.capture(emitter.expression(node.func.value))
    values = []
    invocation = normalize_call(node)
    for argument in invocation.evaluation_order:
        before, value = emitter.capture(emitter.expression(argument.expression))
        setup += before
        values.append(value)
        if isinstance(value.kind, EmptyType):
            return Expression('{' + setup + emitter.coerce(value, wanted, node) + '}', wanted)
    if site.error is not None:
        failure = _fail(emitter, node, wanted, _string(site.error) + '.to_owned()')
        return Expression('{' + setup + failure + '}', wanted)
    name = node.func.attr
    if name == '_asdict':
        code = Expression(_asdict(emitter, node, site, owner), site.mapping.kind)
    elif name == '_make' and site.iterator is not None:
        code = Expression(_make_from_iterator(emitter, node, site, values[0], wanted), wanted)
    elif name == '_make':
        kind = site.record.kind()
        fields = [_field(values[0], index) for index in range(len(site.record.names))]
        code = Expression(_tuple(emitter,node,fields,kind),kind)
    else:
        code = replace_value(emitter,node,owner,zip((keyword.name for keyword in invocation.keywords),values))
    return Expression('{' + setup + emitter.coerce(code, wanted, node) + '}', wanted)
