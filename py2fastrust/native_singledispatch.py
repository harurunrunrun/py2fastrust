"""Typed singledispatch wrappers with live registrations over builtin classes."""
import ast
from dataclasses import dataclass, field

from .native_types import EMPTY, EmptyType, alternatives


DISPATCH_TYPES = frozenset({'object', 'int', 'bool', 'float', 'complex', 'str', 'bytes', 'list', 'tuple',
                            'dict', 'set', 'frozenset', 'range', 'bytearray', 'memoryview'})


@dataclass(eq=False)
class Dispatcher:
    index: int
    plan: object
    node: object
    fallback: object
    registrations: dict = field(default_factory=dict)

    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_python_type_name = 'function'

    @property
    def _native_singledispatch_owner(self):
        return self

    @property
    def _native_kind_tag(self):
        return f'singledispatch_{self.index}'

    @property
    def layout(self):
        return f'NativeSingleDispatch_{self.index}'

    @property
    def rust(self):
        return f'Rc<RefCell<{self.layout}>>'

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape

        return tuple(shape(cell) for cell in (self.fallback, *self.registrations.values()))


@dataclass(frozen=True)
class Registration:
    owner: Dispatcher
    typename: str | None = None

    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_python_type_name = 'function'

    @property
    def _native_singledispatch_owner(self):
        return self.owner

    @property
    def _native_kind_tag(self):
        return f'singledispatch_register_{self.owner.index}_{self.typename}'

    @property
    def rust(self):
        return self.owner.rust

    @property
    def _native_owned_kinds(self):
        return (self.owner,)


@dataclass
class Call:
    result: object
    error: str | None = None
    typename: str | None = None
    function: object = None
    branches: dict = field(default_factory=dict)
    missing_positional: bool = False


def _bind(owner, names, positional, keywords, required):
    values = dict(zip(names, positional))
    for name, value in keywords:
        if name not in names:
            return None, f'TypeError: {owner}() got an unexpected keyword argument {name!r}'
        if name in values:
            return None, f'TypeError: {owner}() got multiple values for argument {name!r}'
        values[name] = value
    if len(positional) > len(names):
        maximum = len(names)
        expected = str(maximum) if required == maximum else f'from {required} to {maximum}'
        count = len(positional)
        noun = 'argument' if maximum == required == 1 else 'arguments'
        return None, f'TypeError: {owner}() takes {expected} positional {noun} but {count} were given'
    for name in names[:required]:
        if name not in values:
            return None, f'TypeError: {owner}() missing 1 required positional argument: {name!r}'
    return values, None


def _records(model):
    records = getattr(model, 'singledispatch_records', None)
    if records is None:
        from .native_owned_kinds import register

        records = model.singledispatch_records = {}
        register(model, lambda: (part for record in records.values() for part in record._native_owned_kinds))
    return records


def analyze(model, plan, node, positional, keywords, *, factory):
    from .native_aot_callables import function_kind
    from .native_classes import ClassUnsupported, shape

    values, error = _bind('singledispatch', ('func',), positional, keywords, 1)
    if error:
        return Call(factory(EMPTY), error)
    held = values['func']
    kind = shape(held)
    if kind is None and not model.final:
        return Call(factory())
    if not function_kind(kind):
        raise ClassUnsupported(node, 'functools.singledispatch needs a typed source function or native callable',
                               types=(('function', kind),), proof='singledispatch original callable')
    records = _records(model)
    index = plan.index, id(node)
    if index not in records:
        fallback = model.cell(plan, node, identity=('singledispatch_fallback',))
        records[index] = Dispatcher(len(records), plan, node, fallback)
    record = records[index]
    _contribute(model, record.fallback, held, node)
    return Call(factory(record))


def construct(emitter, node, call, positional, keywords):
    from .native_classes import Expression, shape

    wanted = shape(call.result)
    if call.error:
        return Expression(_error(emitter, node, wanted, call.error), wanted)
    values, _ = _bind('singledispatch', ('func',), positional, keywords, 1)
    fallback = emitter.coerce(values['func'], shape(wanted.fallback), node)
    fields = ','.join([f'fallback:{fallback}', *(f'for_{key}:None' for key in sorted(wanted.registrations))])
    return Expression(f'Rc::new(RefCell::new({wanted.layout}{{{fields}}}))', wanted)


def supported_attribute(kind, name):
    return any(isinstance(choice, Dispatcher) for choice in alternatives(kind))


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import ClassUnsupported, shape

    kind = shape(receiver)
    if not supported_attribute(kind, node.attr):
        return None
    if not isinstance(kind, Dispatcher) or node.attr != 'register':
        raise ClassUnsupported(node, f'singledispatch attribute {node.attr!r} needs a native wrapper metadata or mixed-receiver adapter; direct register is supported',
                               proof='typed singledispatch wrapper attribute')
    return model.cell(plan, node, Registration(kind))


def emit_attribute(emitter, node, receiver, wanted):
    from .native_classes import Expression

    if isinstance(receiver.kind, Dispatcher) and node.attr == 'register':
        return Expression(f'({receiver.code}).clone()', wanted)
    return None


def _contribute(model, target, value, node):
    if not model.namespace.contribute(target, value, node, force=True):
        model.contribute(target, value, node)


def _explicit_type(kind):
    from .native_aot_callables import function_kind
    from .native_type_objects import BuiltinClass, legacy_class

    if isinstance(kind, BuiltinClass):
        return kind.name
    if function_kind(kind) and len(kind.targets) == 1:
        native = legacy_class(kind.targets[0])
        if native is not None:
            return native.name
    return None


def _annotated_type(provider, node, kind):
    from .native_aot_callables import function_kind
    from .native_classes import ClassUnsupported, Environment
    from .references import BuiltinIdentity

    if function_kind(kind) and len(kind.targets) == len(kind.definitions) == 1:
        target = provider.plans[kind.definitions[0]]
        definition = target.node
        if isinstance(definition, ast.FunctionDef):
            params = definition.args
            annotations = [parameter.annotation for parameter in (*params.posonlyargs, *params.args,
                           *([params.vararg] if params.vararg else []), *params.kwonlyargs,
                           *([params.kwarg] if params.kwarg else [])) if parameter.annotation is not None]
            annotation = annotations[0] if annotations else definition.returns
            if isinstance(annotation, ast.Name) and annotation.id in DISPATCH_TYPES:
                model = provider.model
                name = model.unit.name_for(annotation)
                owner = model.unit.binding_for(annotation)
                if (owner is not None and model.module_owner(owner.owner) and name not in model.global_written_names
                        and not model.namespace.globals_observed
                        and model.builtin_identity(target, annotation, Environment({})) == BuiltinIdentity(annotation.id)):
                    return annotation.id
    raise ClassUnsupported(node, 'singledispatch registration needs an explicit supported builtin class or one original annotation with an unshadowed builtin class',
                           types=(('implementation', kind),), proof='singledispatch registration class identity')


def _register(provider, plan, node, register, positional, keywords, result):
    from .native_aot_callables import function_kind
    from .native_classes import ClassUnsupported, shape

    model = provider.model
    if register.typename is None:
        values, error = _bind('singledispatch.<locals>.register', ('cls', 'func'), positional, keywords, 1)
        if error:
            return Call(result(EMPTY), error)
        explicit, function = values['cls'], values.get('func')
        actual = shape(explicit)
        if actual is None or function is not None and shape(function) is None:
            if not model.final:
                return Call(result())
            raise ClassUnsupported(node, 'singledispatch register arguments remain unresolved', proof='singledispatch registration arguments')
        typename = _explicit_type(actual)
        if function is None or shape(function) == 'none':
            if typename in DISPATCH_TYPES:
                return Call(result(Registration(register.owner, typename)))
            if typename is None:
                typename = _annotated_type(provider, node, actual)
                function = explicit
        if typename not in DISPATCH_TYPES:
            raise ClassUnsupported(node, 'singledispatch supports registration for the native builtin classes; user-defined classes, ABCs and unions need dynamic MRO membership',
                                   types=(('class', actual),), proof='singledispatch builtin class registration')
    else:
        values, error = _bind('singledispatch.<locals>.register.<locals>.<lambda>', ('f',), positional, keywords, 1)
        if error:
            return Call(result(EMPTY), error)
        function = values['f']
        typename = register.typename
    kind = shape(function)
    if kind is None and not model.final:
        return Call(result())
    if not function_kind(kind):
        raise ClassUnsupported(node, 'singledispatch registration needs a captured typed callable implementation',
                               types=(('implementation', kind),), proof='singledispatch implementation lifetime')
    owner = register.owner
    slot = owner.registrations.setdefault(typename, model.cell(owner.plan, owner.node, identity=('singledispatch_registration', typename)))
    _contribute(model, slot, function, node)
    value = result()
    _contribute(model, value, function, node)
    return Call(value, typename=typename, function=function)


def _dispatch_types(model, node, kind):
    from .native_classes import ClassUnsupported, InstanceType, domain
    from .native_type_checks import owner_has_builtin_base
    from .native_vendored_guards import has_builtin_base

    if isinstance(kind, InstanceType):
        owner = model.classes[kind.name]
        from .native_type_checks import _chain
        observed = {'__class__', '__getattribute__', '__getattr__'}
        namespace = getattr(model, 'class_namespaces', None)
        if any(observed.intersection(set(base.fields) | set(base.methods))
               or namespace is not None and any((base.index, name) in namespace.members for name in observed)
               for base in _chain(owner)):
            raise ClassUnsupported(node, 'singledispatch of this source instance needs its observable __class__ lookup',
                                   types=(('argument', kind),), proof='singledispatch source class lookup')
        bases = [name for name in DISPATCH_TYPES if name != 'object' and has_builtin_base(model, owner, name)]
        if len(bases) == 1:
            return (bases[0], 'object')
        if not bases and not owner_has_builtin_base(owner):
            return ('object',)
        raise ClassUnsupported(node, 'singledispatch of this source instance needs its complete builtin MRO',
                               types=(('argument', kind),), proof='singledispatch source instance MRO')
    tag = domain(kind)
    if tag == 'bool':
        return ('bool', 'int', 'object')
    if tag == 'tuple_sequence' or getattr(kind, '_native_named_tuple', False):
        return ('tuple', 'object')
    if getattr(kind, '_native_class_mapping', False):
        tag = 'frozenset' if kind.record.flavor == 'frozenset' else kind.record.category
    return (tag, 'object')


def analyze_call(provider, plan, node, kind, arguments, positional, keywords, environment, *, identity):
    from .native_aot_callables import analyze_values
    from .native_classes import Environment, ClassUnsupported, shape

    model = provider.model
    model.exceptions.require(node)

    def result(tag=None):
        return model.cell(plan, node, tag, identity=('singledispatch_call', kind, identity))

    if isinstance(kind, Registration):
        return _register(provider, plan, node, kind, positional, keywords, result)
    if not positional:
        return Call(result(EMPTY), missing_positional=True)
    effects = getattr(model, 'singledispatch_callback_sites', None)
    if effects is None:
        from .native_callback_effects import register

        effects = model.singledispatch_callback_sites = set()
        register(model, lambda caller, call: (caller.index, id(call)) in effects)
    effects.add((plan.index, id(node)))
    first = shape(positional[0])
    if first is None:
        if not model.final:
            return Call(result())
        raise ClassUnsupported(node, 'singledispatch first positional argument has no solved type', proof='singledispatch argument type')
    call = Call(result())
    inside = Environment(environment)
    for alternative in alternatives(first):
        choices = ('int', 'bool') if alternative == 'int_bool' else (alternative,)
        for concrete in choices:
            if isinstance(concrete, EmptyType):
                continue
            candidates = _dispatch_types(model, node, concrete)
            keys = [key for key in candidates if key in kind.registrations]
            frame = {}
            for key in (*keys, None):
                branch = Environment(environment)
                original = kind.fallback if key is None else kind.registrations[key]
                values = [model.cell_for_kind(concrete), *positional[1:]]
                site = analyze_values(provider, plan, node, original, arguments, values, keywords, branch,
                                      identity=('singledispatch_implementation', kind.index, identity, concrete, key))
                frame[key] = site
                _contribute(model, call.result, site.result, node)
                inside = model.join(inside, branch, node, 'singledispatch_implementation')
            call.branches[concrete] = frame
    model.replace_environment(environment, inside)
    return call


def _error(emitter, node, wanted, message):
    from .native import _string
    from .native_class_builtins import _error as emit_error

    return emit_error(emitter, node, wanted, _string(message) + '.to_owned()').code


def _missing_argument(emitter, node, kind, code, wanted):
    from .native import _string
    from .native_bound_methods import BoundMethodTarget
    from .native_callable_carriers import dispatch
    from .native_class_builtins import _error as emit_error
    from .native_classes import shape

    def source_name(target):
        if isinstance(target, BoundMethodTarget):
            target = target.definition
        if isinstance(target, int):
            definition = emitter.model.callable_cells.plans[target].node
            return '<lambda>' if isinstance(definition, ast.Lambda) else definition.name
        return target.name

    fallback = shape(kind.fallback)
    names = {source_name(target) for target in fallback.targets}
    if len(names) == 1:
        return _error(emitter, node, wanted, f'TypeError: {next(iter(names))} requires at least 1 positional argument')
    name = dispatch(emitter, fallback, f'({code}).borrow().fallback', lambda target, payload: _string(source_name(target)), borrow=True)
    return emit_error(emitter, node, wanted, f'format!("TypeError: {{}} requires at least 1 positional argument",{name})').code


def emit_call(emitter, node, kind, call, code, positional, keywords, wanted):
    from .native_aot_callables import emit_values
    from .native_classes import Expression, shape
    from .native_unions import project

    if call.error:
        return _error(emitter, node, wanted, call.error)
    if call.missing_positional:
        return _missing_argument(emitter, node, kind, code, wanted)
    if isinstance(kind, Registration):
        if call.function is None:
            return emitter.coerce(Expression(f'({code}).clone()', shape(call.result)), wanted, node)
        owner = kind.owner
        first = positional[0] if positional else dict(keywords).get('cls')
        if kind.typename is not None:
            first = positional[0] if positional else dict(keywords)['f']
        elif len(positional) == 2:
            first = positional[1]
        elif 'func' in dict(keywords) and dict(keywords)['func'].kind != 'none':
            first = dict(keywords)['func']
        before, function = emitter.capture(first)
        retained = emitter.coerce(Expression(f'{function.code}.clone()', function.kind), shape(owner.registrations[call.typename]), node)
        returned = emitter.coerce(function, wanted, node)
        return '{' + before + f'({code}).borrow_mut().for_{call.typename}=Some({retained});' + returned + '}'

    handle = emitter.fresh()

    def branch(concrete, value):
        if concrete == 'int_bool':
            name = emitter.fresh()
            return (f'match &({value}){{NativeScalar::Int({name})=>{branch("int", "(*" + name + ")")},'
                    f'NativeScalar::Bool({name})=>{branch("bool", "(*" + name + ")")}}}')
        frame = call.branches[concrete]
        target = emitter.fresh()
        values = [Expression(f'({value}).clone()', concrete), *positional[1:]]

        def invoke(key):
            saved = kind.fallback if key is None else kind.registrations[key]
            return emit_values(emitter,node,frame[key],Expression(target,shape(saved)),values,keywords,wanted).code

        selected = f'{{let {target}={handle}.borrow().fallback.clone();' + invoke(None) + '}'
        for key in reversed(tuple(key for key in frame if key is not None)):
            fetched = emitter.fresh()
            selected = (f'{{let {fetched}={handle}.borrow().for_{key}.clone();if let Some({target})={fetched}{{'
                        + invoke(key) + '}else{' + selected + '}}')
        return selected

    return f'{{let {handle}=&({code});' + project(positional[0].kind, positional[0].code, branch) + '}'


def lifetime_edges(model, edges, targets):
    for record in getattr(model, 'singledispatch_records', {}).values():
        edges['singledispatch', record.index] = {target for kind in record._native_owned_kinds for target in targets(kind)}


def runtime(emitter):
    from .native_classes import shape

    lines = []
    for record in getattr(emitter.model, 'singledispatch_records', {}).values():
        fallback = f'fallback:{emitter.rust_type(shape(record.fallback))}'
        slots = [f'for_{key}:Option<{emitter.rust_type(shape(value))}>' for key, value in sorted(record.registrations.items())]
        lines.append(f'struct {record.layout}{{' + ','.join((fallback, *slots)) + '}')
    return '\n'.join(lines)
