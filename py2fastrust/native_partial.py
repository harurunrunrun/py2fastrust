"""Native partial calls reuse ordinary signature binding over captured values."""

import ast
from dataclasses import dataclass

from .call_semantics import CallArguments
from .native_types import EMPTY, alternatives, immutable, tuple_code


@dataclass(eq=False)
class Partial:
    index: int
    arguments: CallArguments
    function: object
    positional: tuple
    keywords: tuple

    _native_partial = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_python_type_name = 'functools.partial'

    @property
    def _native_kind_tag(self):
        return f'partial_{self.index}'

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return tuple(shape(cell) for cell in (self.function, *self.positional, *(value for _, value in self.keywords)))

    def rust_type(self, emitter):
        call, *captures = map(emitter.rust_type, self._native_owned_kinds)
        return f'Rc<({call},{tuple_code(captures)})>'


@dataclass
class Construction:
    result: object
    error: str | None = None


class PartialMethod(Partial):
    _native_partial=False
    _native_partial_method=True
    _native_python_type_name='functools.partialmethod'


def _capturable(kind):
    """Immutable values, or shared containers of immutable leaves (the partial shares the
    same object, as CPython's partial holds a reference; no leaf can reach the partial back)."""
    from .native_types import ListType
    from .native_class_mappings import mapping_kind
    from .native_classes import shape
    if immutable(kind):return True
    if isinstance(kind, ListType):return kind.element is not None and immutable(kind.element)
    if mapping_kind(kind):
        record = kind.record
        return all(part is not None and immutable(part) for part in (shape(record.key), *((shape(record.value),) if record.category == 'dict' else ())))
    return False


def analyze(model, plan, node, metadata, positional, keywords, *, factory, descriptor=False):
    from .native_classes import ClassUnsupported, domain, shape
    from .native_module_linking import ClassReferenceType
    if descriptor and (plan.class_body is None or not positional):
        raise ClassUnsupported(node,'functools.partialmethod needs a typed source function and a class-body declaration',
                               proof='typed partialmethod descriptor declaration')
    if not positional:
        return Construction(factory(EMPTY), "TypeError: type 'partial' takes at least one argument")

    function_kind = shape(positional[0])
    captures = [shape(value) for value in (*positional[1:], *(value for _, value in keywords))]
    if (function_kind is None or None in captures) and not model.final:return Construction(factory())
    if descriptor:
        from .native_aot_callables import function_kind as source_function
        if not source_function(function_kind) or not function_kind.definitions or function_kind.builtins or function_kind.members or function_kind.methods:
            raise ClassUnsupported(node,'partialmethod needs a plain source function; this target has a custom or nested descriptor protocol',
                                   proof='ordinary source function partialmethod target')
    if any(not _capturable(kind) for kind in captures):
        raise ClassUnsupported(node, 'functools.partial needs immutable captured arguments; mutable or unknown '
                               'arguments need object-lifetime validation across the retained call',
                               types=tuple((f'captured argument {index + 1}', kind) for index, kind in enumerate(captures)
                                           if not _capturable(kind)), proof='native partial captured argument lifetime')
    choices = alternatives(function_kind)
    if any(getattr(kind, '_native_partial', False) for kind in choices):
        raise ClassUnsupported(node, 'functools.partial over another partial needs prefix flattening',
                               proof='native partial composition')
    if not all(domain(kind) in {'function', 'builtin_type'} or isinstance(kind, ClassReferenceType) for kind in choices):
        if all(domain(kind) in {'none','int','bool','int_bool','float','complex','str','bytes',
                                'list','tuple','tuple_sequence','range','dict','set'} for kind in choices):
            return Construction(factory(EMPTY), 'TypeError: the first argument must be callable')
        raise ClassUnsupported(node, 'functools.partial needs a captured native callable target',
                               types=(('target',function_kind),), proof='native partial target')

    if not isinstance(node, ast.Call) or tuple(item.expression for item in metadata.positional) != tuple(node.args):
        raise ClassUnsupported(node, 'indirect construction of functools.partial needs a captured argument layout',
                               proof='native partial construction arguments')
    records = getattr(model, 'native_partial_records', None)
    if records is None:
        records = model.native_partial_records = {}
    key = (plan.index, id(node), descriptor)
    if key not in records:
        arguments = CallArguments(metadata.positional[1:], metadata.keywords)
        kind=PartialMethod if descriptor else Partial
        records[key] = kind(len(records), arguments, positional[0], tuple(positional[1:]), tuple(keywords))
    else:
        record = records[key]
        record.function, record.positional, record.keywords = positional[0], tuple(positional[1:]), tuple(keywords)
    return Construction(factory(records[key]))


def construct(emitter, node, record, positional, keywords):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression, shape
    wanted = shape(record.result)
    if record.error:
        return _error(emitter, node, wanted, _string(record.error) + '.to_owned()')
    captures = tuple_code([value.code for value in positional[1:]] + [value.code for _, value in keywords])
    return Expression(f'Rc::new(({positional[0].code},{captures}))', wanted)


def bind_descriptor(model,plan,node,descriptor,receiver,owner):
    from .call_semantics import Argument
    from .native_classes import ClassUnsupported
    if receiver is None:
        raise ClassUnsupported(node,'class access to partialmethod needs an unbound receiver-first callable',
                               proof='unbound partialmethod descriptor access')
    records=model.native_partial_records
    key=plan.index,id(node),('bound_descriptor',descriptor.index,owner.index)
    if key not in records:
        arguments=CallArguments((Argument(node.value),)+descriptor.arguments.positional,descriptor.arguments.keywords)
        records[key]=Partial(len(records),arguments,descriptor.function,(receiver,*descriptor.positional),descriptor.keywords)
    else:
        record=records[key]
        record.function,record.positional,record.keywords=descriptor.function,(receiver,*descriptor.positional),descriptor.keywords
    model.__dict__.setdefault('bound_partialmethod_sites',{})[plan.index,id(node),owner.index]=records[key]
    return model.cell_for_kind(records[key])


def emit_descriptor(emitter,descriptor,receiver,record):
    from .native_classes import Expression
    before,captured=emitter.capture(descriptor)
    prefix=[f'({receiver.code}).clone()']
    prefix.extend(f'{captured.code}.1.{index}.clone()' for index in range(len(record.positional)-1+len(record.keywords)))
    return Expression('{'+before+f'Rc::new(({captured.code}.0.clone(),{tuple_code(prefix)}))'+'}',record)


def analyze_call(provider, plan, node, capture, arguments, positional, keywords, environment, *, identity):
    from .native_aot_callables import analyze_values
    keyword_metadata = {value.name: value for value in capture.arguments.keywords}
    keyword_metadata.update((value.name, value) for value in arguments.keywords)
    merged = CallArguments(capture.arguments.positional + arguments.positional, tuple(keyword_metadata.values()))
    values = dict(capture.keywords)
    values.update(keywords)
    return analyze_values(provider, plan, node, capture.function, merged, [*capture.positional, *positional],
                          list(values.items()), environment, identity=('partial_call', capture.index, identity))


def emit_call(emitter, node, capture, site, code, positional, keywords, wanted):
    from .native_aot_callables import emit_values
    from .native_classes import Expression, shape
    saved = emitter.fresh()
    target = Expression(f'{saved}.0.clone()', shape(capture.function))
    prefix = [Expression(f'{saved}.1.{index}.clone()', shape(cell)) for index, cell in enumerate(capture.positional)]
    combined = {name: Expression(f'{saved}.1.{index}.clone()', shape(cell))
                for index, (name, cell) in enumerate(capture.keywords, len(prefix))}
    combined.update(keywords)
    call = emit_values(emitter, node, site, target, [*prefix, *positional], list(combined.items()), wanted)
    return '{let '+saved+'=&('+code+');'+call.code+'}'
