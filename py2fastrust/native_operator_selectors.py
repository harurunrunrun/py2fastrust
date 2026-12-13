"""Fixed-name operator selectors over original compiled source members."""
import ast
from dataclasses import dataclass

from .call_semantics import CallArguments
from .native_types import EMPTY, alternatives, immutable, tuple_code

NAMES = frozenset({'attrgetter', 'methodcaller'})


@dataclass(eq=False)
class Selector:
    index: int
    name: str
    paths: tuple
    arguments: CallArguments
    positional: tuple
    keywords: tuple

    _native_operator_selector = True
    _native_reference_cloneable = True
    _native_stored_reference = True

    @property
    def _native_python_type_name(self):
        return 'operator.' + self.name

    @property
    def _native_kind_tag(self):
        return 'operator_selector_' + str(self.index)

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return tuple(shape(cell) for cell in (*self.positional, *(value for _, value in self.keywords)))

    def rust_type(self, emitter):
        return 'Rc<' + tuple_code(map(emitter.rust_type, self._native_owned_kinds)) + '>'


@dataclass
class Construction:
    result: object
    error: str | None = None


@dataclass
class Member:
    result: object
    owner: object = None
    class_member: object = None
    field: object = None
    method: object = None
    missing: bool = False
    builtin_method: object = None


@dataclass
class Lookup:
    name: str
    result: object
    branches: dict


@dataclass
class Invocation:
    result: object
    paths: tuple = ()
    call: object = None
    error: str | None = None


def create(model, plan, node, name, metadata, positional, keywords, factory):
    from .native_classes import ClassUnsupported, domain, shape

    method = name == 'methodcaller'
    if keywords and not method:
        return Construction(factory(EMPTY), 'TypeError: attrgetter() takes no keyword arguments')
    if not positional:
        error = 'methodcaller needs at least one argument, the method name' if method else 'attrgetter expected 1 argument, got 0'
        return Construction(factory(EMPTY), 'TypeError: ' + error)
    count = 1 if method else len(positional)
    for value in positional[:count]:
        kind = shape(value)
        if kind is None and not model.final:
            return Construction(factory())
        if all(domain(part) != 'str' for part in alternatives(kind)):
            noun = 'method' if method else 'attribute'
            return Construction(factory(EMPTY), 'TypeError: ' + noun + ' name must be a string')
    expressions = [item.expression for item in metadata.positional[:count]]
    if not all(isinstance(item, ast.Constant) and type(item.value) is str for item in expressions):
        raise ClassUnsupported(node, f'operator.{name} needs literal member names; runtime-selected attribute lookup is not implemented',
                               proof='fixed operator selector names')
    captures = (*positional[count:], *(value for _, value in keywords))
    capture_kinds = [shape(value) for value in captures]
    if None in capture_kinds and not model.final:
        return Construction(factory())
    if not all(immutable(kind) for kind in capture_kinds):
        raise ClassUnsupported(node, 'operator.methodcaller cannot yet retain these captured argument types; immutable typed arguments are implemented',
                               proof='operator method argument ownership')

    records = model.__dict__.setdefault('operator_selectors', {})
    key = (plan.index, id(node))
    selector = records.get(key)
    if selector is None:
        paths = tuple((item.value,) if method else tuple(item.value.split('.')) for item in expressions)
        selector = Selector(len(records), name, paths, CallArguments(metadata.positional[count:], metadata.keywords),
                            tuple(positional[count:]), tuple(keywords))
        records[key] = selector
    else:
        selector.positional, selector.keywords = tuple(positional[count:]), tuple(keywords)
    return Construction(factory(selector))


def emit_create(emitter, record, positional, keywords):
    from .native_classes import Expression, shape

    kind = shape(record.result)
    captures = [value.code for value in positional[1:]] + [value.code for _, value in keywords] if kind.name == 'methodcaller' else []
    return Expression('Rc::new(' + tuple_code(captures) + ')', kind)


def _member(provider, node, receiver, name):
    from .native_aot_callables import function_kind
    from .native_bound_methods import BoundMethodTarget
    from .native_classes import Cell, ClassUnsupported, InstanceType, domain, shape
    from .native_finite_attributes import BUILTIN_TYPES

    model = provider.model
    if not isinstance(receiver, InstanceType):
        builtin = BUILTIN_TYPES.get(domain(receiver))
        if builtin is not None and not hasattr(builtin, name):
            return Member(Cell(EMPTY), missing=True)
        bound = _builtin_bound_method(receiver, name)
        if bound is not None:
            return Member(model.cell_for_kind(bound), builtin_method=bound)
        raise ClassUnsupported(node, f'operator selector needs an attribute lookup adapter for {name!r} on this receiver',
                               types=(('receiver', receiver),), proof='resolved selector attribute lookup')

    owner = model.classes[receiver.name]
    registry = model.class_namespaces
    member = registry.lookup(owner, name)
    field = owner.fields.get(name)
    if member is not None and member.descriptor == 'pending' and not model.final:
        return Member(Cell())
    if member is not None and member.plan is not None:
        if member.descriptor != 'function' or (field is not None and field.written) or getattr(member, 'function_slot_writes', False):
            raise ClassUnsupported(node, f'operator selector for {name!r} needs dynamic descriptor binding or method shadowing',
                                   proof='plain source method lookup')
        target = BoundMethodTarget(provider.definition(member.plan), receiver.name)
        provider.bound_methods.used.add(target)
        return Member(Cell('function', (target,)), owner, member, method=target)

    from .native_class_slots import check_class_access
    if member is not None:
        check_class_access(model, owner, name, node)
    if member is None and field is None:
        if name.startswith('__') and name.endswith('__'):
            raise ClassUnsupported(node, f'operator selector for {name!r} needs its special attribute protocol',
                                   proof='source selector special attribute lookup')
        return Member(Cell(EMPTY), missing=True) if model.final else Member(Cell())
    result = Cell()
    if member is not None:
        value = registry.field(member, node)
        for kind in alternatives(shape(value)):
            if (function_kind(kind) or getattr(kind, '_native_property', False) or
                    isinstance(kind, InstanceType) and '__get__' in model.classes[kind.name].methods):
                raise ClassUnsupported(node, f'operator selector for {name!r} needs its class data descriptor protocol',
                                       proof='ordinary class field lookup')
        if not model.namespace.contribute(result, value, node, force=True):
            model.contribute(result, value, node)
    if field is not None and not model.namespace.contribute(result, field.cell, node, force=True):
        model.contribute(result, field.cell, node)
    return Member(result, owner, member, field)


def _builtin_bound_method(receiver, name):
    """Bound methods of builtin values whose retained payload is the receiver itself."""
    from .native_int_bit_methods import BitMethod, NAMES as BIT_NAMES, INTEGERS
    from .native_int_operator_methods import OperatorMethod, NAMES as OPERATOR_NAMES, RECEIVERS
    from .native_class_text_predicates import _method as text_method
    if name in BIT_NAMES and receiver in INTEGERS:return BitMethod(name, receiver)
    if name in OPERATOR_NAMES and receiver in RECEIVERS:return OperatorMethod(name, receiver)
    if receiver in {'str', 'bytes'}:
        method = text_method(receiver, name)
        if method is not None and method.bound:return method
    return None


def analyze_call(provider, plan, node, kind, positional, keywords, environment, *, identity):
    from .native_aot_callables import analyze_values
    from .native_classes import Cell, shape
    from .native_types import EmptyType

    model = provider.model
    if keywords:
        return Invocation(Cell(EMPTY), error=f'TypeError: {kind.name}() takes no keyword arguments')
    if len(positional) != 1:
        return Invocation(Cell(EMPTY), error=f'TypeError: {kind.name} expected 1 argument, got {len(positional)}')
    if isinstance(shape(positional[0]), EmptyType):
        return Invocation(Cell(EMPTY))

    paths = []
    for count, path in enumerate(kind.paths):
        receiver = positional[0]
        lookups = []
        for index, name in enumerate(path):
            result = model.cell(plan, node, identity=('operator_lookup', kind.index, count, index, identity))
            branches = {}
            for part in alternatives(shape(receiver)):
                if part is None or isinstance(part, EmptyType):
                    continue
                selected = _member(provider, node, part, name)
                branches[part] = selected
                if not model.namespace.contribute(result, selected.result, node, force=True):
                    model.contribute(result, selected.result, node)
            lookups.append(Lookup(name, result, branches))
            receiver = result
            if isinstance(shape(receiver), EmptyType):
                return Invocation(receiver, (*paths, tuple(lookups)))
        paths.append(tuple(lookups))
    results = tuple(path[-1].result for path in paths)
    if kind.name == 'methodcaller' and shape(results[0]) is not None:
        active = getattr(model, 'operator_method_calls', None)
        if active is None:
            model.operator_method_calls = active = set()
            from .native_callback_effects import register
            register(model, lambda caller, source: (caller.index, id(source)) in active)
        active.add((plan.index, id(node)))
        call = analyze_values(provider, plan, node, results[0], kind.arguments, list(kind.positional),
                              list(kind.keywords), environment, identity=('methodcaller', kind.index, identity))
        return Invocation(call.result, tuple(paths), call)
    return Invocation(results[0] if len(results) == 1 else Cell('tuple', results), tuple(paths))


def _read(emitter, node, receiver, lookup):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_classes import Expression, shape
    from .native_copy_scalar_fields import load
    from .native_module_linking import ClassReferenceType
    from .native_unions import project

    wanted = shape(lookup.result)
    registry = emitter.model.class_namespaces

    def branch(kind, code):
        current = Expression('(' + code + ').clone()', kind)
        selected = lookup.branches[kind]
        if selected.builtin_method is not None:
            return emitter.coerce(Expression(current.code, selected.builtin_method), wanted, node)
        if selected.missing:
            message = 'format!(' + _string("AttributeError: '{}' object has no attribute " + repr(lookup.name)) + ',' + _type_name(emitter,current,node) + ')'
            return _error(emitter, node, wanted, message).code
        if selected.method is not None:
            method = emitter.model.callable_cells.bound_methods.expression(emitter, selected.method, current)
            return emitter.coerce(method, wanted, node)
        owner = selected.owner
        if selected.class_member is None:
            index = list(owner.fields).index(lookup.name)
            read = emitter.at(f'class_get_{owner.index}_{index}(&({current.code}))', node)
            return emitter.coerce(Expression(read, shape(selected.field.cell)), wanted, node)

        reference = Expression(f'({code}).borrow().class_definition.clone()', ClassReferenceType(owner.index))
        found = registry.emit_get(emitter, node, reference, selected.class_member, instance=True, owner=owner)
        fallback = emitter.coerce(found, wanted, node)
        if selected.field is None:
            return fallback
        index = list(owner.fields).index(lookup.name)
        value, item = emitter.fresh(), emitter.fresh()
        found_field = load(emitter.model, owner, code, index)
        matched = emitter.coerce(Expression(item, shape(selected.field.cell)), wanted, node)
        return f'{{let {value}={{{found_field}}};match {value}{{Some({item})=>{matched},None=>{fallback}}}}}'

    return Expression(project(receiver.kind, receiver.code, branch), wanted)


def emit_call(emitter, node, kind, site, code, positional, wanted, *, source_call_location=None):
    from .native import _string
    from .native_aot_callables import emit_values
    from .native_class_builtins import _error
    from .native_classes import Expression, shape
    from .native_types import EmptyType, TupleType

    if site.error:
        return _error(emitter, node, wanted, _string(site.error) + '.to_owned()').code
    if isinstance(positional[0].kind, EmptyType):
        return emitter.coerce(positional[0], wanted, node)
    setup, original = emitter.capture(positional[0])
    outputs = []
    for path in site.paths:
        receiver = original
        for lookup in path:
            before, receiver = emitter.capture(_read(emitter, node, receiver, lookup))
            setup += before
            if isinstance(receiver.kind, EmptyType):
                return '{' + setup + emitter.coerce(receiver, wanted, node) + '}'
        outputs.append(receiver)
    if site.call is not None:
        holder = emitter.fresh()
        setup += f'let {holder}=&({code});'
        actual = [Expression(f'{holder}.{index}.clone()', shape(cell)) for index, cell in enumerate(kind.positional)]
        named = [(name, Expression(f'{holder}.{index}.clone()', shape(cell)))
                 for index, (name, cell) in enumerate(kind.keywords, start=len(actual))]
        value = emit_values(emitter, node, site.call, outputs[0], actual, named, wanted,
                            source_call_location=source_call_location or node)
    elif len(outputs) == 1:
        value = outputs[0]
    else:
        value = Expression(tuple_code(item.code for item in outputs), TupleType(tuple(item.kind for item in outputs)))
    return '{' + setup + emitter.coerce(value, wanted, node) + '}'
