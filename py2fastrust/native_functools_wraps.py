"""Typed functools.wraps for the default metadata of original source functions."""
from dataclasses import dataclass


TEXT_FIELDS = {'__name__': 'name', '__qualname__': 'qualname', '__module__': 'module', '__doc__': 'doc'}


@dataclass(eq=False)
class Factory:
    index: int
    wrapped: object

    _native_wraps_factory = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_python_type_name = 'functools.partial'

    @property
    def _native_kind_tag(self):return f'wraps_factory_{self.index}'

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return (shape(self.wrapped),)

    def rust_type(self, emitter):return f'Rc<{emitter.rust_type(self._native_owned_kinds[0])}>'


@dataclass
class Result:
    result: object
    error: str | None = None


def analyze(model, plan, node, positional, keywords, *, factory):
    from .native_aot_callables import function_kind
    from .native_classes import ClassUnsupported, shape
    from .native_types import EMPTY

    named = dict(keywords)
    if set(named) & {'assigned', 'updated'} or len(positional) > 1:
        raise ClassUnsupported(node, 'functools.wraps requires default assigned and updated metadata fields', proof='default wraps metadata contract')
    invalid = next((key for key in named if key != 'wrapped'), None)
    if invalid is not None:
        return Result(factory(EMPTY), f'TypeError: wraps() got an unexpected keyword argument {invalid!r}')
    if positional and 'wrapped' in named:
        return Result(factory(EMPTY), "TypeError: wraps() got multiple values for argument 'wrapped'")
    wrapped = positional[0] if positional else named.get('wrapped')
    if wrapped is None:
        return Result(factory(EMPTY), "TypeError: wraps() missing 1 required positional argument: 'wrapped'")
    kind = shape(wrapped)
    if kind is None and not model.final:return Result(factory())
    if not function_kind(kind) or kind.targets != kind.definitions:
        raise ClassUnsupported(node, 'functools.wraps needs a source function whose metadata can be read by the native runtime',
                               types=(('wrapped', kind),), proof='finite source function metadata')
    records = model.__dict__.setdefault('wraps_factories', {})
    key = plan.index, id(node)
    record = records.setdefault(key, Factory(len(records), wrapped))
    record.wrapped = wrapped
    return Result(factory(record))


def emit(emitter, node, record, positional, keywords):
    from .native_classes import Expression, shape
    from .native_class_builtins import _error
    from .native import _string

    wanted = shape(record.result)
    if record.error:return _error(emitter, node, wanted, _string(record.error) + '.to_owned()')
    wrapped = positional[0] if positional else dict(keywords)['wrapped']
    return Expression(f'Rc::new({wrapped.code})', wanted)


def analyze_call(model, plan, node, factory, positional, keywords):
    from .native_aot_callables import function_kind
    from .native_classes import Cell, ClassUnsupported, shape
    if len(positional) != 1 or keywords:
        raise ClassUnsupported(node, 'the native functools.wraps factory accepts one original source function as its decorator argument',
                               proof='native wraps decorator application')
    wrapper = positional[0]
    kind = shape(wrapper)
    if kind is None and not model.final:return Cell()
    if not function_kind(kind) or len(kind.definitions) != 1 or kind.targets != kind.definitions:
        raise ClassUnsupported(node, 'functools.wraps requires one original source function as the native wrapper',
                               types=(('wrapper', kind),), proof='original source function wrapper')
    target = kind.definitions[0]
    source = model.callable_cells.plans[target].node
    if not (model.is_module_plan(plan) and node in source.decorator_list):
        raise ClassUnsupported(node, 'metadata updates through functools.wraps are supported during decoration of an original module-level function',
                               proof='original source decorator publication')
    pending = list(shape(factory.wrapped).definitions)
    seen = set()
    while pending:
        child = pending.pop()
        if child == target:
            raise ClassUnsupported(node, 'this functools.wraps decoration would create a cycle in retained function metadata',
                                   proof='acyclic wrapped function lifetime')
        if child in seen:continue
        seen.add(child)
        previous = metadata_kind(model, child)
        if previous is not None:pending.extend(previous.definitions)
    targets = model.__dict__.setdefault('wraps_metadata_targets', {})
    cell = targets.setdefault(target, Cell())
    if not model.namespace.contribute(cell, factory.wrapped, node, force=True):model.contribute(cell, factory.wrapped, node)
    return wrapper


def metadata_kind(model, target):
    from .native_classes import shape
    cell = getattr(model, 'wraps_metadata_targets', {}).get(target)
    return shape(cell) if cell is not None else None


def metadata_name(target):return f'ClassWrappedMetadata_{target}'


def metadata_declaration(model, target):
    from .native_callable_carriers import family_type
    wrapped = family_type(metadata_kind(model, target))
    return (f'struct {metadata_name(target)}{{wrapped:{wrapped},name:NativeText,'
            'qualname:NativeText,module:NativeText,doc:Option<NativeText>}')


def emit_call(emitter, node, factory, code, positional, wanted):
    from .native_classes import Expression, shape
    from .native_function_metadata import text_code

    wrapper = positional[0]
    target = wrapper.kind.definitions[0]
    source = shape(factory.wrapped)
    saved, value = emitter.fresh(), emitter.fresh()
    wrapped = Expression(f'(*{saved})', source)
    assigned = [f'{field}:' + text_code(emitter, name, wrapped) for name, field in TEXT_FIELDS.items()]
    payload = emitter.coerce(Expression(wrapped.code + '.clone()', source), metadata_kind(emitter.model, target), node)
    initializer = f'{metadata_name(target)}{{wrapped:{payload},' + ','.join(assigned) + '}'
    converted = emitter.coerce(Expression(value, wrapper.kind), wanted, node)
    return (f'{{let {saved}={code};let {value}={wrapper.code};'
            f'*{value}.wraps_metadata.borrow_mut()=Some({initializer});{converted}}}')
