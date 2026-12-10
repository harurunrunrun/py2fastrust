"""PEP 604 unions over proved builtin class identities."""
import ast
from dataclasses import dataclass
from itertools import product


CLASS_NAMES = frozenset({
    'object', 'type', 'NoneType', 'bool', 'int', 'float', 'complex', 'str',
    'bytes', 'bytearray', 'memoryview', 'list', 'tuple', 'dict', 'set', 'range',
    'slice', 'Union',
})


@dataclass(frozen=True)
class RuntimeTypeUnion:
    members: tuple[str, ...]
    _native_runtime_type_union = True
    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_python_name = 'typing.Union'
    _native_python_type_name = 'typing.Union'
    rust = 'Rc<()>'

    @property
    def _native_kind_tag(self):
        return 'type_union_' + '_'.join(self.members)


def _pieces(kind):
    from .native_aot_callables import function_kind
    from .native_type_objects import BuiltinClass, legacy_class

    if isinstance(kind, RuntimeTypeUnion):
        return (kind.members,)
    if kind == 'none':
        return (None,)
    classes = (kind,) if isinstance(kind, BuiltinClass) else (
        tuple(legacy_class(target) for target in kind.targets) if function_kind(kind) else ())
    if classes and all(part is not None and part.name in CLASS_NAMES for part in classes):
        return tuple((part.name,) for part in classes)
    return ()


def _candidate(kind):
    from .native_aot_callables import function_kind
    from .native_module_linking import ClassReferenceType
    from .native_type_objects import BuiltinClass, legacy_class
    return (isinstance(kind, (RuntimeTypeUnion, BuiltinClass, ClassReferenceType))
            or function_kind(kind) and any(legacy_class(target) is not None for target in kind.targets))


def _join(model, first, second):
    from .native_type_objects import class_kind

    members = tuple(dict.fromkeys((first or ('NoneType',)) + (second or ('NoneType',))))
    return class_kind(model, members[0]) if len(members) == 1 else RuntimeTypeUnion(members)


def analyze(model, plan, node, operator, left, right, identity):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives

    if not isinstance(operator, ast.BitOr):
        return None
    a, b = shape(left), shape(right)
    sides = alternatives(a), alternatives(b)
    if not any(_candidate(part) for side in sides for part in side):
        return None
    result = model.cell(plan, node, identity=identity)
    if (a is None or b is None) and not model.final:
        return result
    pieces = [[_pieces(part) for part in side] for side in sides]
    if not all(side and all(side) for side in pieces):
        raise ClassUnsupported(node, 'runtime type unions require proved builtin class operands or None; source classes, parameterized generics and arbitrary values need their own runtime classinfo representation',
                               types=(('left', a), ('right', b)), proof='finite builtin runtime type union operands')
    left_parts, right_parts = (tuple(part for group in side for part in group) for side in pieces)
    for first, second in product(left_parts, right_parts):
        if first is not None or second is not None:
            model.contribute(result, model.cell_for_kind(_join(model, first, second)), node)
    return result


def emit(emitter, node, operator, left, right, wanted):
    from .native_aot_callables import function_kind
    from .native_callable_carriers import dispatch
    from .native_classes import Expression
    from .native_type_objects import BuiltinClass, legacy_class
    from .native_types import alternatives
    from .native_unions import project

    if not isinstance(operator, ast.BitOr):
        return None
    if not any(_candidate(part) for value in (left, right) for part in alternatives(value.kind)):
        return None

    def members(value, callback):
        def branch(kind, code):
            if function_kind(kind):
                return dispatch(emitter, kind, code, lambda target, payload: callback((legacy_class(target).name,)), borrow=True)
            return callback(_pieces(kind)[0])
        return project(value.kind, value.code, branch)

    def pair(first, second):
        if first is None and second is None:
            message = '"TypeError: unsupported operand type(s) for |: \'NoneType\' and \'NoneType\'".to_owned()'
            return emitter.at(f'Err::<{emitter.rust_type(wanted)},String>({message})', node)
        result = _join(emitter.model, first, second)
        code = result.rust if isinstance(result, BuiltinClass) else 'Rc::new(())'
        return emitter.coerce(Expression(code, result), wanted, node)

    code = members(left, lambda first: members(right, lambda second: pair(first, second)))
    return Expression(f'{{let _=(&({left.code}),&({right.code}));{code}}}', wanted)


def attribute_kind(model, kind, name):
    from .native_type_objects import class_kind
    from .native_types import TupleType

    if name == '__args__':
        return TupleType(tuple(class_kind(model, member) for member in kind.members))
    if name == '__origin__':
        return class_kind(model, 'Union')
    if name == '__parameters__':
        return TupleType(())
    if name in {'__name__', '__qualname__', '__module__'}:
        return 'str'
    return None


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives

    parts = alternatives(shape(receiver))
    if not parts or not all(isinstance(part, RuntimeTypeUnion) for part in parts):
        return None
    result = model.cell(plan, node)
    for part in parts:
        kind = attribute_kind(model, part, node.attr)
        if kind is None:
            raise ClassUnsupported(node, f'typing.Union attribute {node.attr!r} has no native runtime metadata adapter',
                                   proof='runtime type union metadata')
        model.contribute(result, model.cell_for_kind(kind), node)
    model.__dict__.setdefault('runtime_union_attributes', set()).add((plan.index, id(node)))
    return result


def emit_attribute(emitter, node):
    from .native_classes import Expression
    from .native_types import tuple_code
    from .native_unions import project

    if (emitter.plan.index, id(node)) not in getattr(emitter.model, 'runtime_union_attributes', ()):
        return None
    wanted = emitter.kind(node)
    before, value = emitter.capture(emitter.expression(node.value))

    def branch(kind, _code):
        output = attribute_kind(emitter.model, kind, node.attr)
        if node.attr == '__args__':
            code = tuple_code(part.rust for part in output.fields)
        elif node.attr == '__origin__':
            code = output.rust
        elif node.attr == '__parameters__':
            code = '()'
        elif node.attr == '__module__':
            code = 'NativeText::from("typing")'
        else:
            code = 'NativeText::from("Union")'
        return emitter.coerce(Expression(code, output), wanted, node)

    return Expression('{' + before + project(value.kind, value.code, branch) + '}', wanted)


def show(kind):
    from .native import _string
    names = ('None' if member == 'NoneType' else 'typing.Union' if member == 'Union' else member for member in kind.members)
    return _string(' | '.join(names)) + '.to_owned()'


def comparison(emitter, operator, left, right, node):
    from .native_classes import ClassUnsupported, Expression
    from .native_types import alternatives
    from .native_unions import project

    if not any(isinstance(part, RuntimeTypeUnion) for value in (left, right) for part in alternatives(value.kind)):
        return None
    if not isinstance(operator, (ast.Eq, ast.NotEq, ast.Is, ast.IsNot)):
        raise ClassUnsupported(node, 'typing.Union supports equality and identity; ordering and containment require their runtime operator protocol',
                               proof='runtime type union comparison')

    def pair(a, x, b, y):
        if not isinstance(a, RuntimeTypeUnion) and not isinstance(b, RuntimeTypeUnion):
            return emitter.comparison(operator, Expression(x, a), Expression(y, b), node)
        if not isinstance(a, RuntimeTypeUnion) or not isinstance(b, RuntimeTypeUnion):
            equal = 'false'
        elif isinstance(operator, (ast.Is, ast.IsNot)):
            equal = f'Rc::ptr_eq(&({x}),&({y}))'
        else:
            equal = str(set(a.members) == set(b.members)).lower()
        return '!(' + equal + ')' if isinstance(operator, (ast.NotEq, ast.IsNot)) else equal

    return project(left.kind, left.code, lambda a, x: project(right.kind, right.code, lambda b, y: pair(a, x, b, y)))
