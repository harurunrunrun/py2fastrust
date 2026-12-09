"""``dict.fromkeys(iterable[, value])`` following dict_fromkeys in Objects/dictobject.c (3.14).

The receiver may be the builtin dict type or an instance. The iterable is consumed in order and
each key is stored with the same value object (None by default), so a mutable
value is shared by every key. Later duplicates keep the first insertion.

``collections.defaultdict.fromkeys`` is the inherited classmethod: it builds a
defaultdict whose default_factory is None.
"""
import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class FromkeysMethod:
    flavor: str
    _native_fromkeys_method = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_python_type_name = 'builtin_function_or_method'

    @property
    def _native_kind_tag(self):
        return 'fromkeys_method_' + self.flavor


@dataclass
class FromkeysCall:
    result: object
    record: object = None
    iterator: object = None
    error: str | None = None


def _flavor(kind):
    from .native_class_mappings import mapping_kind
    from .native_module_calls import BuiltinRef
    from .native_type_objects import BuiltinClass
    from .references import BuiltinIdentity

    if mapping_kind(kind) and kind.record.flavor in {'dict', 'defaultdict'}:
        return kind.record.flavor
    if kind == BuiltinClass('dict') or getattr(kind, 'targets', ()) == (BuiltinIdentity('dict'),):
        return 'dict'
    if getattr(kind, 'targets', ()) == (BuiltinRef('collections', 'defaultdict'),):
        return 'defaultdict'
    return None


def supports(kind, name):
    from .native_types import alternatives
    return name == 'fromkeys' and all(_flavor(choice) is not None for choice in alternatives(kind))


def acquire(model, plan, node, receiver):
    from .native_classes import shape
    from .native_types import alternatives

    kind = shape(receiver)
    if not supports(kind, node.attr):
        return None
    result = model.cell(plan, node)
    for choice in alternatives(kind):
        method = FromkeysMethod(_flavor(choice))
        model.namespace.contribute(result, model.cell_for_kind(method), node, force=True)
    return result


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_types import alternatives
    from .native_unions import project

    if node.attr != 'fromkeys' or not all(isinstance(part, FromkeysMethod) for part in alternatives(wanted)):
        return None
    setup, owner = emitter.capture(emitter.expression(node.value))
    code = project(owner.kind, owner.code, lambda kind, _: emitter.coerce(Expression('()',FromkeysMethod(_flavor(kind))), wanted, node))
    return Expression('{' + setup + code + '}', wanted)


def _receiver(model, plan, node, environment):
    """'dict' for the builtin dict type, 'defaultdict' for collections.defaultdict, else None."""
    from .references import BuiltinIdentity
    from .native_classes import shape
    function = node.func
    if not isinstance(function, ast.Attribute) or function.attr != 'fromkeys':
        return None
    if isinstance(function.value, ast.Name) and model.builtin_identity(plan, function.value, environment) == BuiltinIdentity('dict'):
        return 'dict'
    if not _named(function.value, 'defaultdict'):
        return None
    kind = shape(model.expression(plan, function.value, environment))
    members = getattr(kind, 'members', ())
    if (members and not kind.definitions and not kind.builtins and not kind.methods
            and all((member.module, member.name) == ('collections', 'defaultdict') for member in members)):
        return 'defaultdict'
    return None


def _named(value, name):
    return isinstance(value, ast.Name) and value.id == name or isinstance(value, ast.Attribute) and value.attr == name


def requires_frames(unit):
    for node in ast.walk(unit.tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'fromkeys'
                and (_named(node.func.value, 'dict') or _named(node.func.value, 'defaultdict'))):
            return True
    return False


def analyze(model, plan, node, environment):
    from .native_classes import ClassUnsupported, shape, tuple_cell
    from .native_types import TupleType

    flavor = _receiver(model, plan, node, environment)
    if flavor is None:
        return None
    sites = model.__dict__.setdefault('dict_fromkeys_sites', {})
    sites.pop((plan.index, id(node)), None)
    positional = []
    for argument in node.args:
        if not isinstance(argument, ast.Starred):
            positional.append(model.expression(plan, argument, environment))
            continue
        expanded = model.expression(plan, argument.value, environment)
        kind = shape(expanded)
        if kind is None and not model.final:
            return model.cell(plan, node)
        if not isinstance(kind, TupleType):
            raise ClassUnsupported(argument, 'dict.fromkeys positional expansion needs a fixed tuple; this iterable has no runtime argument-packing adapter',
                                   types=(('expanded argument', kind),), proof='fixed expanded dict.fromkeys binding')
        fields = expanded.root().args if tuple_cell(expanded) else (model.cell_for_kind(field) for field in kind.fields)
        positional.extend(fields)
    if any(keyword.arg is None for keyword in node.keywords):
        raise ClassUnsupported(node, 'dict.fromkeys keyword expansion needs a keyword-mapping adapter', proof='expanded fromkeys keyword binding')
    keywords = [(keyword.arg, model.expression(plan, keyword.value, environment)) for keyword in node.keywords]
    site = analyze_call(model, plan, node, FromkeysMethod(flavor), positional, keywords, environment)
    sites[(plan.index, id(node))] = site
    return model.remember(plan, node, site.result)


def _binding_error(method, positional, keywords):
    if keywords:
        return f'TypeError: {method.flavor}.fromkeys() takes no keyword arguments'
    if not positional:
        return 'TypeError: fromkeys expected at least 1 argument, got 0'
    if len(positional) > 2:
        return f'TypeError: fromkeys expected at most 2 arguments, got {len(positional)}'
    return None


def analyze_call(model, plan, node, method, positional, keywords, environment):
    from .native_classes import Cell
    from .native_types import EMPTY

    flavor = method.flavor
    identity = ('fromkeys', flavor)
    error = _binding_error(method, positional, keywords)
    if error is not None:
        return FromkeysCall(model.cell(plan,node,EMPTY,identity=identity),error=error)
    source = positional[0]
    fill = positional[1] if len(positional) == 2 else Cell('none')
    record = model.mappings.record(plan, node, 'dict', 'fromkeys', flavor=flavor)
    if flavor == 'defaultdict':
        if record.default_factory is None:
            record.default_factory = Cell()
        model.contribute(record.default_factory, Cell('none'), node)
    record.source = source
    iterator = model.iterators.source(plan, node, source, ('dict_fromkeys', flavor), environment=environment)
    record.source_type = iterator
    item = model.iterators.demand(plan, node, Cell(iterator), environment)
    model.mappings.contribute_key(record, item, node)
    model.contribute(record.value, fill, node)
    return FromkeysCall(model.cell(plan,node,record.kind,identity=identity),record,iterator)


def emit(emitter, node):
    from .native_classes import Expression
    from .native_types import tuple_field
    site = getattr(emitter.model, 'dict_fromkeys_sites', {}).get((emitter.plan.index, id(node)))
    if site is None:
        return None
    setup, positional = '', []
    for argument in node.args:
        expanded = isinstance(argument, ast.Starred)
        before, value = emitter.capture(emitter.expression(argument.value if expanded else argument))
        setup += before
        if expanded:
            positional.extend(Expression(tuple_field(value.code,index) + '.clone()', field)
                              for index,field in enumerate(value.kind.fields))
        else:
            positional.append(value)
    for keyword in node.keywords:
        before, _ = emitter.capture(emitter.expression(keyword.value))
        setup += before
    result = emit_call(emitter, node, site, positional, emitter.kind(node))
    return Expression('{' + setup + result.code + '}',result.kind)


def emit_call(emitter, node, site, positional, wanted):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression, shape

    if site.error is not None:
        return _error(emitter,node,wanted,_string(site.error) + '.to_owned()')
    record, iterator = site.record, site.iterator
    record.emitted = True
    source = positional[0]
    fill = positional[1] if len(positional) == 2 else Expression('()', 'none')
    owner, key = emitter.fresh(), emitter.fresh()
    mappings = emitter.model.mappings
    if record.flavor == 'defaultdict':
        created = mappings.defaultdicts.new(emitter, record, Expression('()', 'none'))
    else:
        created = mappings._new(emitter, record)
    code = 'let ' + owner + '=' + created + ';'
    more, cursor = emitter.capture(emitter.model.iterators.construct(emitter, node, source, kind=iterator))
    code += more
    pulled = emitter.model.iterators.pull(emitter, node, cursor)
    target = Expression(owner, record.kind)
    value = Expression(emitter.coerce(fill, shape(record.value), node), shape(record.value))
    code += 'loop{let Some(' + key + ')=(' + pulled.code + ')else{break;};' + mappings._set(emitter, node, target, Expression(key, pulled.kind), value) + '}'
    return Expression(emitter.coerce(Expression('{' + code + owner + '}', record.kind), wanted, node), wanted)
