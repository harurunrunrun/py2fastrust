"""``@dataclasses.dataclass`` classes as ordinary native instances.

The decorator is applied at class creation (Lib/dataclasses.py, 3.14): the
annotated class-body names become fields in declaration order, ``__init__``
binds them (``self.name = value`` per field), ``__eq__`` compares the field
tuples of two instances of the same class, ``__hash__`` is None and
``__repr__`` shows ``Name(field=repr, ...)``. Methods the class defines
itself are kept. The generated methods are lowered directly here; no Python
source is synthesized.

Implemented layout: one undecorated-call ``@dataclass`` decorator, simple
field names, constant immutable defaults and ``field(default_factory=list/set/dict)``
or ``field(default=constant)``. Other options and field forms remain
positioned diagnostics.
"""
import ast
from dataclasses import dataclass as _record, field as _field
from types import SimpleNamespace

from .call_semantics import FunctionSignature, CallBindingError
from .native_module_calls import BuiltinRef

DATACLASS = BuiltinRef('dataclasses', 'dataclass')
FIELD = BuiltinRef('dataclasses', 'field')
IMMUTABLE = (int, float, str, bool, bytes, type(None))


@_record
class Field:
    name: str
    node: object
    default: object = None      # ast.Constant node, or None
    factory: str | None = None  # builtin factory name


@_record(eq=False)
class Record:
    owner: object
    fields: list
    signature: object
    validated: bool = False
    user_methods: frozenset = frozenset()
    frozen: bool = False
    slots: bool = False

    def generates(self, name):return name not in self.user_methods


def _unsupported(node, message, proof):
    from .native_classes import ClassUnsupported
    return ClassUnsupported(node, message, proof=proof)


# Decorator options accepted with the value that keeps the implemented
# behaviour; frozen accepts both values.
OPTION_DEFAULTS = {'init': True, 'repr': True, 'eq': True, 'order': False, 'unsafe_hash': False,
                   'match_args': True, 'kw_only': False, 'slots': False, 'weakref_slot': False}


def options(node):
    """{'frozen': bool} for admitted decorator keywords, or None."""
    if not isinstance(node, ast.Call):return {'frozen': False}
    result = {'frozen': False}
    for keyword in node.keywords:
        value = keyword.value
        if keyword.arg is None or not (isinstance(value, ast.Constant) and type(value.value) is bool):return None
        if keyword.arg in ('frozen', 'slots'):result[keyword.arg] = value.value
        elif OPTION_DEFAULTS.get(keyword.arg, not value.value) != value.value:return None
    return result


def decorator_shape(node):
    """The decorator syntax admitted for dataclass: a name or attribute, called with admitted options or not."""
    if isinstance(node, ast.Call):
        if node.args or options(node) is None:return False
        node = node.func
    return isinstance(node, ast.Name) or isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)


def _constant(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)) and isinstance(node.operand, ast.Constant):
        return type(node.operand.value) in (int, float) and type(node.operand.value) is not bool
    return isinstance(node, ast.Constant) and isinstance(node.value, IMMUTABLE)


def _field_call(node):
    """(default, factory) of field(default=...) / field(default_factory=list|set|dict), or None."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'field' and not node.args):return None
    if len(node.keywords) != 1 or node.keywords[0].arg is None:return None
    keyword = node.keywords[0]
    if keyword.arg == 'default' and _constant(keyword.value):return keyword.value, None
    if keyword.arg == 'default_factory' and isinstance(keyword.value, ast.Name) and keyword.value.id in {'list', 'set', 'dict'}:
        return None, keyword.value.id
    return None


def plan(model, owner):
    """Record the field layout of a decorated class definition."""
    node = owner.node
    if len(node.decorator_list) != 1 or not decorator_shape(node.decorator_list[0]):
        raise _unsupported(node, 'class-decorator evaluation and native class-object replacement are not implemented; a single @dataclass decorator, optionally with frozen and default-valued options, is', 'class decorator identity')
    if node.bases or node.keywords or node.type_params:
        raise _unsupported(node, 'a dataclass with bases, class keywords or type parameters needs inherited field collection; that layout is not implemented', 'dataclass field inheritance')
    fields = []
    user = set()
    for statement in node.body:
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant) or isinstance(statement, ast.Pass):continue
        if isinstance(statement, ast.FunctionDef):
            user.add(statement.name);continue
        if not (isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name) and statement.simple):
            raise _unsupported(statement, 'this dataclass body statement needs class-attribute and field-collection semantics that are not implemented; annotated fields and methods are', 'dataclass body statement')
        annotation = statement.annotation
        if any(isinstance(child, (ast.Call, ast.Lambda, ast.NamedExpr, ast.Await, ast.Yield, ast.YieldFrom)) for child in ast.walk(annotation)):
            raise _unsupported(annotation, 'this dataclass field annotation would be evaluated with effects; only name, attribute, subscript and constant annotations are implemented', 'dataclass annotation evaluation')
        if any(isinstance(child, (ast.Name, ast.Attribute)) and (getattr(child, 'id', None) or getattr(child, 'attr', None)) in {'ClassVar', 'InitVar', 'KW_ONLY'} for child in ast.walk(annotation)):
            raise _unsupported(annotation, 'ClassVar, InitVar and KW_ONLY dataclass pseudo-fields are not implemented', 'dataclass pseudo-field')
        name = statement.target.id
        if name.startswith('__') and not name.endswith('__'):
            raise _unsupported(statement, 'a private (name-mangled) dataclass field is not implemented', 'dataclass private field')
        if any(existing.name == name for existing in fields):
            raise _unsupported(statement, 'a dataclass field declared twice is not implemented', 'dataclass repeated field')
        value = statement.value
        if value is None:fields.append(Field(name, statement))
        elif _constant(value):fields.append(Field(name, statement, default=value))
        else:
            parts = _field_call(value)
            if parts is None:
                raise _unsupported(value, 'this dataclass default needs Field object or mutable-default validation; constant defaults, field(default=constant) and field(default_factory=list/set/dict) are implemented', 'dataclass field default')
            fields.append(Field(name, statement, default=parts[0], factory=parts[1]))
    defaulted = [item.default is not None or item.factory is not None for item in fields]
    if any(defaulted[index] and not defaulted[index + 1] for index in range(len(fields) - 1)):
        raise _unsupported(node, 'a non-default dataclass field after a defaulted field raises TypeError at class creation; that error path is not implemented', 'dataclass field order')
    if user & {'__eq__', '__hash__', '__repr__', '__init__', '__setattr__', '__delattr__', '__post_init__'}:
        raise _unsupported(node, 'a dataclass that defines its own special methods needs the decorator\'s overwrite rules; that combination is not implemented', 'dataclass special method combination')
    names = tuple(item.name for item in fields)
    for child in ast.walk(model.tree):
        deleted = isinstance(child, ast.Delete) and any(isinstance(target, ast.Attribute) and target.attr in names for target in child.targets)
        if deleted or isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id == 'delattr':
            raise _unsupported(child, 'deleting a dataclass field makes the generated __eq__ and __repr__ raise AttributeError; that path is not implemented', 'dataclass field deletion')
    frozen = options(node.decorator_list[0])['frozen']
    if frozen:
        for child in ast.walk(model.tree):
            targets = (child.targets if isinstance(child, ast.Assign) else [child.target] if isinstance(child, (ast.AugAssign, ast.AnnAssign)) else [])
            if any(isinstance(item, ast.Attribute) and item.attr in names for target in targets for item in ast.walk(target)) or isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id == 'setattr':
                raise _unsupported(child, 'assigning a field of a frozen dataclass raises dataclasses.FrozenInstanceError; that error path is not implemented', 'frozen dataclass assignment')
    signature = FunctionSignature.declaration(('self',) + names, default_names=tuple(item.name for item, flag in zip(fields, defaulted) if flag))
    slots = options(node.decorator_list[0]).get('slots', False)
    if slots:
        # __slots__ only changes reflection and attribute creation; programs
        # that could observe either are rejected here or in slots_guard.
        for child in ast.walk(model.tree):
            name = (child.id if isinstance(child, ast.Name) else child.attr if isinstance(child, ast.Attribute)
                    else child.value if isinstance(child, ast.Constant) and isinstance(child.value, str) else None)
            if name in {'__dict__', '__slots__', '__weakref__', 'vars', 'setattr', 'delattr', '__getstate__', '__setstate__'}:
                raise _unsupported(child, 'a slotted dataclass changes __dict__, __slots__, weak references and attribute creation; '
                                   'programs that reach these protocols are not implemented', 'slotted dataclass reflection')
    record = Record(owner, fields, signature, user_methods=frozenset(user), frozen=frozen, slots=slots)
    registry(model)[owner.index] = record
    from .native_classes import Field as ClassField
    for item in fields:
        owner.fields.setdefault(item.name, ClassField(item.name)).written = True
    return record


def slots_guard(model, owner):
    """A slotted instance cannot gain attributes that are not fields."""
    record = record_of(model, owner)
    if record is None or not record.slots:return
    names = {item.name for item in record.fields}
    extra = sorted(name for name, value in owner.fields.items() if name not in names and getattr(value, 'written', False))
    if extra:
        raise _unsupported(owner.node, 'assigning attribute ' + repr(extra[0]) + ' on a slotted dataclass raises AttributeError; that error path is not implemented', 'slotted dataclass attribute creation')


def registry(model):
    result = getattr(model, 'dataclass_records', None)
    if result is None:result = model.dataclass_records = {}
    return result


def record_of(model, owner):return registry(model).get(owner.index)


def record_of_kind(model, kind):
    from .native_classes import InstanceType
    if not isinstance(kind, InstanceType) or kind.name not in model.classes:return None
    return record_of(model, model.classes[kind.name])


def field_statement(model, plan, node):
    """The Field of a ``name: T = field(...)`` declaration in a dataclass body, or None.

    The decorator replaces that class attribute by the field default, or
    removes it when there is none. Its class-attribute value here is the
    default (or None as a placeholder); direct class-attribute access to a
    removed default is rejected by `class_member_guard`.
    """
    owner = getattr(plan, 'class_body', None)
    record = record_of(model, owner) if owner is not None else None
    if record is None:return None
    return next((item for item in record.fields if item.node is node and node.value is not None and not _constant(node.value)), None)


def analyze_field_statement(model, plan, node, environment):
    from .native_classes import Cell
    item = field_statement(model, plan, node)
    if item is None:return False
    value = Cell(_constant_kind(item.default)) if item.default is not None else Cell('none')
    model.target(plan, node.target, value, environment)
    return True


def emit_field_statement(emitter, node):
    from .native_classes import Expression
    item = field_statement(emitter.model, emitter.plan, node)
    if item is None:return None
    value = constant_expression(emitter, item.default) if item.default is not None else Expression('()', 'none')
    return emitter.assign(node.target, value)


def instance_field(model, owner, member):
    """A dataclass field read on an instance: __init__ always stores it, so no class fallback."""
    record = record_of(model, owner)
    return record is not None and member.plan is None and any(item.name == member.name for item in record.fields)


def class_member_guard(model, owner, name, node):
    record = record_of(model, owner)
    if record is None:return
    item = next((item for item in record.fields if item.name == name), None)
    if item is not None and item.default is None and item.factory is not None:
        raise _unsupported(node, 'the dataclass decorator removes class attribute ' + repr(name) + ' (its field has a default factory); that missing class-attribute lookup is not implemented', 'dataclass removed class attribute')


def prepare_definition(model, plan, node, environment):
    """Evaluate the decorator expression and prove it is dataclasses.dataclass."""
    from .native_classes import shape
    owner = model.classes.get(model.definition_name(node))
    record = record_of(model, owner) if owner is not None else None
    if record is None:return
    decorator = node.decorator_list[0]
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    kind = shape(model.expression(plan, target, environment))
    if kind is None and not model.final:
        from .native_guard_flow import AnalysisPending
        raise AnalysisPending()
    if not getattr(kind, '_native_function_reference', False) or kind.targets != (DATACLASS,):
        raise _unsupported(decorator, 'this class decorator is not proved to be dataclasses.dataclass; arbitrary class decorators are not implemented', 'dataclass decorator identity')
    record.validated = True


def emit_prepare_definition(emitter, node):
    owner = emitter.model.classes.get(emitter.model.definition_name(node))
    if owner is None or record_of(emitter.model, owner) is None:return ''
    decorator = node.decorator_list[0]
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    return 'let _=' + emitter.expression(target).code + ';'


def _target(record):
    return SimpleNamespace(signature=record.signature, qualified_name=record.owner.node.name + '.__init__', node=record.owner.node)


def analyze_construct(model, plan, node, owner, arguments, positional, keywords, environment, identity):
    """Bind the generated __init__ and contribute every field value."""
    from .native_classes import Cell
    from .native_aot_callables import binding_error
    from .native_types import EMPTY
    record = record_of(model, owner)
    try:record.signature.plan(arguments, implicit_count=1, allow_variadic=True)
    except CallBindingError as error:
        return None, binding_error(_target(record), arguments, error, implicit_count=1)
    defaults = {}
    for item in record.fields:
        if item.factory == 'list':
            defaults[item.name] = model.cell(plan, node, 'list', (Cell(),), identity=('dataclass_default', owner.index, item.name, identity))
        elif item.factory in {'set', 'dict'}:
            if _passed(record, item, positional, keywords):continue
            created = model.mappings.record(plan, node, item.factory, identity=('dataclass_default', owner.index, item.name, identity))
            defaults[item.name] = model.cell_for_kind(created.kind)
        elif item.default is not None:
            defaults[item.name] = Cell(_constant_kind(item.default))
    bound = record.signature.bind([Cell()] + list(positional), list(keywords), defaults).by_name
    for item in record.fields:
        destination = model.field(owner, item.name, node, writing=True)
        if not model.namespace.contribute(destination, bound[item.name], node, force=True):model.contribute(destination, bound[item.name], node)
    return bound, None


def _constant_value(node):
    if isinstance(node, ast.UnaryOp):
        value = _constant_value(node.operand)
        return -value if isinstance(node.op, ast.USub) else +value
    return node.value


def _constant_kind(node):
    value = _constant_value(node)
    return {bool:'bool', int:'int', float:'float', str:'str', bytes:'bytes', type(None):'none'}[type(value)]


def constant_expression(emitter, node):
    from .native_classes import Expression
    from .native import _string
    value = _constant_value(node)
    kind = _constant_kind(node)
    if kind == 'bool':return Expression('true' if value else 'false', 'bool')
    if kind == 'none':return Expression('()', 'none')
    if kind == 'int':return Expression(emitter.literal(value), 'int', value)
    if kind == 'str':return Expression('NativeText::from(' + _string(value) + ')', 'str')
    if kind == 'float':
        from .native_float_identity import literal
        return Expression(literal(emitter, repr(value) + '_f64', value, None), 'float')
    raise _unsupported(node, 'this dataclass default constant kind is not implemented', 'dataclass default constant')


def _passed(record, item, positional, keywords):
    """Whether this call supplies the field, so its default factory is never called."""
    names = [name for name, _ in (keywords.items() if isinstance(keywords, dict) else keywords)]
    return item.name in names or item.name in [field.name for field in record.fields[:len(positional)]]


def emit_values(emitter, node, owner, positional, keywords):
    """Field values in declaration order, coerced to their stored field kinds."""
    from .native_classes import Expression, shape
    record = record_of(emitter.model, owner)
    defaults = {}
    for item in record.fields:
        kind = shape(owner.fields[item.name].cell)
        if item.factory == 'list':
            defaults[item.name] = Expression('class_list(Vec::<' + emitter.rust_type(kind.element) + '>::new())', kind)
        elif item.factory in {'set', 'dict'}:
            if _passed(record, item, positional, keywords):continue
            from .native_classes import ClassUnsupported
            created = [record for key, record in emitter.model.mappings.sites.items()
                       if key[:4] == (emitter.plan.index, id(node), item.factory, item.factory) and len(key) == 5
                       and isinstance(key[4], tuple) and key[4][:3] == ('dataclass_default', owner.index, item.name)]
            if len(created) != 1:
                raise ClassUnsupported(node, 'this dataclass ' + item.factory + ' default factory has no unique allocation site for this call',
                                       types=(('field', kind),), proof='dataclass default factory layout')
            created[0].emitted = True
            fresh = Expression(emitter.model.mappings._new(emitter, created[0]), created[0].kind)
            defaults[item.name] = Expression(emitter.coerce(fresh, kind, node), kind)
        elif item.default is not None:
            defaults[item.name] = constant_expression(emitter, item.default)
    bound = record.signature.bind([Expression('()', 'none')] + list(positional), list(keywords), defaults).by_name
    return [emitter.coerce(bound[item.name], shape(owner.fields[item.name].cell), node) for item in record.fields]


def contains_dataclass(model, kind, seen=None):
    from .native_types import alternatives, ListType, TupleType, TupleSequenceType
    seen = set() if seen is None else seen
    if kind is None or id(kind) in seen:return False
    seen.add(id(kind))
    for part in alternatives(kind):
        if record_of_kind(model, part) is not None:return True
        if isinstance(part, (ListType, TupleSequenceType)) and contains_dataclass(model, part.element, seen):return True
        if isinstance(part, TupleType) and any(contains_dataclass(model, field, seen) for field in part.fields):return True
        for child in getattr(part, '_native_owned_kinds', ()):
            if contains_dataclass(model, child, seen):return True
        record = getattr(part, 'record', None)
        if record is not None and hasattr(record, 'key'):
            from .native_classes import shape
            if contains_dataclass(model, shape(record.key), seen) or contains_dataclass(model, shape(getattr(record, 'value', None)), seen):return True
    return False


def comparison(emitter, operator, left, right, node):
    """Generated __eq__: same class -> field tuple equality; otherwise identity fallback."""
    from .native_classes import Expression, ClassUnsupported
    model = emitter.model
    if not isinstance(operator, (ast.Eq, ast.NotEq, ast.In, ast.NotIn, ast.Lt, ast.LtE, ast.Gt, ast.GtE)):return None
    left_record, right_record = record_of_kind(model, left.kind), record_of_kind(model, right.kind)
    if left_record is None and right_record is None:
        if isinstance(operator, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)) and (contains_dataclass(model, left.kind) or contains_dataclass(model, right.kind)):
            raise ClassUnsupported(node, 'comparing or searching a container that holds dataclass instances needs the generated __eq__ inside that container comparison; direct instance comparisons are implemented',
                                   types=(('left', left.kind), ('right', right.kind)), proof='dataclass equality inside containers')
        return None
    if not isinstance(operator, (ast.Eq, ast.NotEq)):return None
    if left.kind != right.kind:
        other = right if left_record is not None else left
        from .native_classes import domain
        if domain(other.kind) == 'object':
            raise ClassUnsupported(node, 'comparing a dataclass with another class instance needs reflected __eq__ dispatch; that is not implemented', proof='dataclass reflected equality')
        code = 'false'
    else:
        record = left_record
        owner = record.owner
        parts = []
        for item in record.fields:
            index = list(owner.fields).index(item.name)
            from .native_classes import shape
            kind = shape(owner.fields[item.name].cell)
            # Every field is stored by __init__ and no field is ever deleted (see `plan`).
            a = Expression('class_get_' + str(owner.index) + '_' + str(index) + '(&(' + left.code + ')).expect("dataclass field is initialized")', kind)
            b = Expression('class_get_' + str(owner.index) + '_' + str(index) + '(&(' + right.code + ')).expect("dataclass field is initialized")', kind)
            from .native_float_identity import scalar_comparison
            first, second = emitter.fresh(), emitter.fresh()
            a_value, b_value = Expression(first, kind), Expression(second, kind)
            same = scalar_comparison(emitter, ast.Eq(), a_value, b_value, node, identity=True)
            if same is None:same = emitter.comparison(ast.Eq(), a_value, b_value, node)
            parts.append('{let ' + first + '=' + a.code + ';let ' + second + '=' + b.code + ';' + same + '}')
        from .native_value_classes import identity_equal
        code = '(' + identity_equal(model, left.kind, left.code, right.code) + '||(' + ('&&'.join(parts) or 'true') + '))'
    return '!(' + code + ')' if isinstance(operator, ast.NotEq) else code


def _reaches(model, kind, owner, seen):
    """True when a value of `kind` may contain an instance of `owner` (a possible repr cycle)."""
    from .native_types import alternatives, ListType, TupleType, TupleSequenceType
    from .native_classes import InstanceType, shape
    if kind is None or id(kind) in seen:return False
    seen.add(id(kind))
    for part in alternatives(kind):
        if isinstance(part, InstanceType):
            if part.name in model.classes and model.classes[part.name] is owner:return True
            target = model.classes.get(part.name)
            if target is not None and any(_reaches(model, shape(item.cell), owner, seen) for item in target.fields.values()):return True
        elif isinstance(part, (ListType, TupleSequenceType)):
            if _reaches(model, part.element, owner, seen):return True
        elif isinstance(part, TupleType):
            if any(_reaches(model, field, owner, seen) for field in part.fields):return True
        else:
            for child in getattr(part, '_native_owned_kinds', ()):
                if _reaches(model, child, owner, seen):return True
            record = getattr(part, 'record', None)
            if record is not None and hasattr(record, 'key'):
                if _reaches(model, shape(record.key), owner, seen) or _reaches(model, shape(getattr(record, 'value', None)), owner, seen):return True
    return False


def unhashable(model, kind):
    record = record_of_kind(model, kind)
    return record.owner.node.name if record is not None and not record.frozen else None


def display(model, emitter, owner, receiver):
    """The generated __repr__ body, as a Rust String expression over `receiver`."""
    from .native_classes import Expression, shape
    from .native import _string
    record = record_of(model, owner)
    parts = []
    for item in record.fields:
        index = list(owner.fields).index(item.name)
        kind = shape(owner.fields[item.name].cell)
        if _reaches(model, kind, owner, set()):
            raise _unsupported(owner.node, 'a dataclass whose fields can reach an instance of the same class needs the recursive-repr guard; that layout is not implemented', 'dataclass recursive repr')
        value = Expression('class_get_' + str(owner.index) + '_' + str(index) + '(' + receiver + ').expect("dataclass field is initialized")', kind)
        parts.append(_string(item.name + '=') + '.to_owned()+&(' + emitter.show(value, owner.node, True) + ')')
    return 'format!("{}({})",' + _string(owner.node.name) + ',[' + ','.join('String::from(' + part + ')' for part in parts) + '].join(", "))' if parts else _string(owner.node.name + '()') + '.to_owned()'


class DataclassesAdapter:
    """``dataclass`` and ``field`` are values; their calls are lowered only at class definitions."""
    NAMES = frozenset({'dataclass', 'field'})
    TYPES = frozenset()

    @staticmethod
    def match_type(emitter, node, value, name):return 'false'

    @staticmethod
    def member_type_name(name):return 'function'

    @staticmethod
    def analyze(model, plan, node, identity, call_arguments, arguments, keywords, environment, *, factory):
        raise _unsupported(node, 'calling dataclasses.' + identity.name + '() outside a supported class decorator or field default needs the runtime class transformation; that call is not implemented',
                           'dataclasses runtime call')

    @staticmethod
    def emit(emitter, node, identity, record, arguments, keywords):
        raise _unsupported(node, 'dataclasses.' + identity.name + '() runtime calls are not implemented', 'dataclasses runtime call')
