"""Typed obj storage and rich comparisons for exposed functools.KeyWrapper values."""
import ast
from dataclasses import dataclass

from .native_types import EMPTY, EmptyType, alternatives


@dataclass(frozen=True)
class WrappedKeyType:
    record: object
    _native_cmp_wrapper = True
    _native_python_name = 'functools.KeyWrapper'
    _native_stored_reference = True
    _native_reference_cloneable = True

    @property
    def _native_kind_tag(self):
        return 'cmp_wrapper_' + str(self.record.index)

    @property
    def rust(self):
        return 'NativeCmpWrapper_' + str(self.record.index)

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return self.record.factory, shape(self.record.obj)


@dataclass(eq=False)
class WrappedKey:
    index: int
    factory: object
    obj: object
    emitted: bool = False


def factory(kind):
    from .native_cmp_keys import CmpKeyType
    if isinstance(kind, CmpKeyType):
        return kind
    if isinstance(kind, WrappedKeyType):
        return kind.record.factory
    return None


def factory_value(value):
    from .native_classes import Expression
    if isinstance(value.kind, WrappedKeyType):
        return Expression('(' + value.code + ').factory.clone()', value.kind.record.factory)
    return value


def _bind(positional, keywords):
    count = len(positional) + len(keywords)
    if count > 1:
        return None, f'TypeError: K() takes at most 1 argument ({count} given)'
    value = positional[0] if positional else dict(keywords).get('obj')
    if value is None:
        return None, "TypeError: K() missing required argument 'obj' (pos 1)"
    return value, None


def analyze_call(model, plan, node, kind, positional, keywords, identity):
    from .native_classes import Cell
    obj, error = _bind(positional, keywords)
    if error is not None:
        return Cell(EMPTY), error
    if not hasattr(model, 'cmp_wrapper_records'):
        model.cmp_wrapper_records = {}
        from .native_owned_kinds import register
        register(model, lambda: (WrappedKeyType(record) for record in model.cmp_wrapper_records.values()))
    records = model.cmp_wrapper_records
    key = plan.index, id(node), factory(kind), identity
    if key not in records:
        stored = model.cell(plan, node, identity=('cmp_wrapper_object', key[2:]))
        records[key] = WrappedKey(len(records), factory(kind), stored)
    record = records[key]
    if not model.namespace.contribute(record.obj, obj, node, force=True):
        model.contribute(record.obj, obj, node)
    return Cell(WrappedKeyType(record)), None


def emit_call(emitter, node, callee, wrapped, positional, keywords):
    from .native_classes import Expression, shape
    obj, error = _bind(positional, keywords)
    assert error is None
    wrapped.record.emitted = True
    captured = factory_value(callee)
    stored = emitter.coerce(obj, shape(wrapped.record.obj), node)
    return Expression('Rc::new(' + wrapped.rust + '{factory:' + captured.code + ',obj:' + stored + '})', wrapped)


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import ClassUnsupported, shape
    kinds = alternatives(shape(receiver))
    if not any(factory(kind) is not None for kind in kinds):
        return None
    if node.attr != 'obj' or not all(factory(kind) is not None for kind in kinds):
        raise ClassUnsupported(node, 'functools.KeyWrapper only exposes the obj field for a proved wrapper receiver',
                               types=(('receiver', shape(receiver)),), proof='comparison-key obj field')
    result = model.cell(plan, node)
    for kind in kinds:
        value = kind.record.obj if isinstance(kind, WrappedKeyType) else model.cell_for_kind('none')
        if not model.namespace.contribute(result, value, node, force=True):
            model.contribute(result, value, node)
    return result


def emit_attribute(emitter, node, wanted):
    from .native_classes import Expression, shape
    from .native_unions import project
    if node.attr != 'obj' or not any(factory(kind) is not None for kind in alternatives(emitter.kind(node.value))):
        return None
    before, value = emitter.capture(emitter.expression(node.value))

    def load(kind, code):
        result = (Expression('(' + code + ').obj.clone()', shape(kind.record.obj))
                  if isinstance(kind, WrappedKeyType) else Expression('()', 'none'))
        return emitter.coerce(result, wanted, node)

    return Expression('{' + before + project(value.kind, value.code, load) + '}', wanted)


def may_compare(kind):
    return any(factory(branch) is not None for branch in alternatives(kind))


def analyze_comparison(operators, plan, node, index, operator, left, right, environment):
    from .native_classes import Cell, ClassUnsupported, shape
    from .native_class_operators import COMPARISON
    from .native_cmp_keys import analyze_comparison as analyze_callback
    a, b = shape(left), shape(right)
    if type(operator) not in COMPARISON or a is None or b is None or not (may_compare(a) or may_compare(b)):
        return None
    callbacks = {}
    operators.cmp_wrappers[plan.index, id(node), index] = callbacks
    for first in alternatives(a):
        for second in alternatives(b):
            if isinstance(first, WrappedKeyType) and isinstance(second, WrappedKeyType):
                callbacks[first, second] = analyze_callback(operators.model, plan, node, first.record.factory,
                    first.record.obj, environment, right=second.record.obj, identity=('wrapper', index, first, second))
            elif operators._has_source_comparison(first) or operators._has_source_comparison(second):
                raise ClassUnsupported(node, 'mixed source rich comparison and functools.KeyWrapper reflection needs a resolved comparison protocol',
                                       types=(('left', first), ('right', second)), proof='proved comparison-key operands')
    return Cell('bool')


def emit_comparison(operators, emitter, node, index, operator, left, right):
    from .native_classes import Expression, shape
    from .native_cmp_keys import compare as compare_callback
    from .native_unions import project
    callbacks = operators.cmp_wrappers.get((emitter.plan.index, id(node), index))
    if callbacks is None:
        return None

    def pair(first, lhs, second, rhs):
        if isinstance(first, EmptyType) or isinstance(second, EmptyType):
            return 'native_empty::<bool>(' + (lhs if isinstance(first, EmptyType) else rhs) + ')'
        if factory(first) is None and factory(second) is None:
            return emitter.comparison_builtin(operator, Expression(lhs, first), Expression(rhs, second), node)
        if factory(first) is None or factory(second) is None:
            return emitter.at('Err::<bool,String>("TypeError: other argument must be K instance".to_owned())', node)
        if (first, second) not in callbacks:
            return emitter.at('Err::<bool,String>("AttributeError: object".to_owned())', node)
        return compare_callback(emitter, node, callbacks[first, second], factory_value(Expression(lhs, first)),
            operator, Expression('(' + lhs + ').obj.clone()', shape(first.record.obj)),
            Expression('(' + rhs + ').obj.clone()', shape(second.record.obj)))

    return Expression(project(left.kind, left.code, lambda first, lhs:
        project(right.kind, right.code, lambda second, rhs: pair(first, lhs, second, rhs))), 'bool')


def runtime(model, emitter):
    from .native_classes import shape
    lines = []
    for record in getattr(model, 'cmp_wrapper_records', {}).values():
        if record.emitted:
            kind = WrappedKeyType(record)
            lines.append('struct ' + kind.rust + '{factory:' + emitter.rust_type(record.factory) +
                         ',obj:' + emitter.rust_type(shape(record.obj)) + '}')
    return lines
