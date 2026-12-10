"""Typed NewType markers with CPython's value-preserving call semantics."""
from dataclasses import dataclass
from types import SimpleNamespace

from .call_semantics import CallBindingError, FunctionSignature
from .native_types import EMPTY, ListType, TupleSequenceType, TupleType, alternatives


SIGNATURE = FunctionSignature.declaration(('self', 'name', 'tp'))
ATTRIBUTES = frozenset({'__name__', '__qualname__', '__module__', '__supertype__'})


@dataclass(eq=False)
class MarkerRecord:
    index: int
    module: str
    supertype: object


@dataclass(frozen=True)
class NewTypeValue:
    record: MarkerRecord
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_identity_call = True
    _native_python_type_name = 'NewType'

    @property
    def _native_kind_tag(self):
        return f'new_type_{self.record.index}'

    @property
    def rust(self):
        return f'Rc<NativeNewType_{self.record.index}>'

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return (shape(self.record.supertype),)


@dataclass
class Factory:
    result: object
    marker: NewTypeValue | None = None
    error: str | None = None


def _reaches(kind, record, seen=frozenset()):
    if kind in seen:
        return False
    if isinstance(kind, NewTypeValue) and kind.record is record:
        return True
    seen = seen | {kind}
    if isinstance(kind, (ListType, TupleSequenceType)):
        return _reaches(kind.element, record, seen)
    if isinstance(kind, TupleType):
        return any(_reaches(child, record, seen) for child in kind.fields)
    parts = alternatives(kind)
    if parts != (kind,):
        return any(_reaches(child, record, seen) for child in parts)
    return any(_reaches(child, record, seen) for child in getattr(kind, '_native_owned_kinds', ()))


def analyze_factory(model, plan, node, metadata, positional, keywords, factory):
    from .native_aot_callables import binding_error
    from .native_classes import Cell, ClassUnsupported, shape

    try:
        bound = SIGNATURE.bind([None, *positional], keywords)
    except CallBindingError as error:
        constructor = SimpleNamespace(signature=SIGNATURE, qualified_name='NewType.__init__', node=node)
        return Factory(factory(EMPTY), error=binding_error(constructor, metadata, error, implicit_count=1))
    if any(part not in {None, 'str'} for part in alternatives(shape(bound['name']))):
        raise ClassUnsupported(node, 'typing.NewType names need a builtin str; other values require the name membership and rpartition protocols',
                               proof='NewType text metadata')
    sites = model.__dict__.setdefault('native_new_types', {})
    key = plan.index, id(node)
    if key not in sites:
        sites[key] = NewTypeValue(MarkerRecord(len(sites), plan.module_name, Cell()))
    marker = sites[key]
    if _reaches(shape(bound['tp']), marker.record):
        raise ClassUnsupported(node, 'typing.NewType construction would make its supertype storage recursively contain this marker',
                               proof='finite NewType supertype storage')
    model.contribute(marker.record.supertype, bound['tp'], node)
    return Factory(factory(marker), marker)


def emit_factory(emitter, node, factory, positional, keywords):
    from .native import _string
    from .native_classes import Expression, shape

    if factory.error is not None:
        from .native_class_builtins import _error
        return _error(emitter, node, EMPTY, _string(factory.error) + '.to_owned()')
    bound = SIGNATURE.bind([None, *positional], keywords)
    marker = factory.marker
    name = emitter.coerce(bound['name'], 'str', node)
    supertype = emitter.coerce(bound['tp'], shape(marker.record.supertype), node)
    return Expression(f'Rc::new(NativeNewType_{marker.record.index}{{name:{name},supertype:{supertype}}})', marker)


def call_error(positional, keywords):
    if keywords:
        return 'TypeError: _typing._idfunc() takes no keyword arguments'
    if len(positional) != 1:
        return f'TypeError: _typing._idfunc() takes exactly one argument ({len(positional)} given)'
    return None


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import shape

    kinds = alternatives(shape(receiver))
    if node.attr not in ATTRIBUTES or not all(isinstance(kind, NewTypeValue) for kind in kinds):
        return None
    if node.attr != '__supertype__':
        return model.cell(plan, node, 'str')
    result = model.cell(plan, node)
    for kind in kinds:
        model.contribute(result, kind.record.supertype, node)
    return result


def emit_attribute(emitter, node, owner, wanted):
    from .native import _string
    from .native_classes import Expression, shape
    from .native_unions import project

    if node.attr not in ATTRIBUTES or not all(isinstance(kind, NewTypeValue) for kind in alternatives(owner.kind)):
        return None
    setup, owner = emitter.capture(owner)

    def branch(kind, code):
        if node.attr == '__supertype__':
            value = Expression(f'({code}).supertype.clone()', shape(kind.record.supertype))
        elif node.attr == '__module__':
            value = Expression(f'NativeText::from({_string(kind.record.module)})', 'str')
        elif node.attr == '__name__':
            value = Expression(f'NativeText::from(({code}).name.as_str().rsplit(\'.\').next().unwrap())', 'str')
        else:
            value = Expression(f'({code}).name.clone()', 'str')
        return emitter.coerce(value, wanted, node)
    return Expression('{' + setup + project(owner.kind, owner.code, branch) + '}', wanted)


def display(value):
    from .native import _string
    return f'format!("{{}}.{{}}",{_string(value.kind.record.module)},({value.code}).name.as_str())'


def runtime(emitter):
    from .native_classes import shape
    return '\n'.join(f'struct NativeNewType_{record.index}{{name:NativeText,supertype:{emitter.rust_type(shape(record.supertype))}}}'
                     for marker in getattr(emitter.model, 'native_new_types', {}).values()
                     for record in (marker.record,))
