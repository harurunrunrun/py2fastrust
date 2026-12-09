"""Captured divmod calls share the integer and binary64 quotient kernels."""
from itertools import product

from .native_types import TupleType, alternatives, union_type
from .references import BuiltinIdentity

INTEGRAL = frozenset({'int', 'bool', 'int_bool'})
NUMERIC = INTEGRAL | {'float'}
SEALED = NUMERIC | {'str', 'bytes', 'none', 'list', 'tuple', 'function', 'range', 'globals_dict'}


def requires_frames(analysis):
    return any(BuiltinIdentity('divmod') in fact.identity.alternatives
               for facts in analysis.scopes.values() for fact in facts.calls.values())


def binding_error(arguments, keywords, *, method=False):
    if method:
        if keywords:
            return 'TypeError: wrapper __divmod__() takes no keyword arguments'
        if len(arguments) != 2:
            return f'TypeError: expected 1 argument, got {len(arguments)-1}'
        return None
    if keywords:
        return 'TypeError: divmod() takes no keyword arguments'
    if len(arguments) != 2:
        return f'TypeError: divmod expected 2 arguments, got {len(arguments)}'
    return None


def _kind(left, right, integer, node, *, method=False):
    from .native_classes import ClassUnsupported, domain
    tags = {domain(left), domain(right)}
    if method and (not tags <= NUMERIC or domain(left) in INTEGRAL and domain(right) not in INTEGRAL):
        from .native_builtin_singletons import NOT_IMPLEMENTED
        return NOT_IMPLEMENTED
    if not tags <= SEALED:
        raise ClassUnsupported(node, 'divmod on these operands requires __divmod__/__rdivmod__ special-method dispatch; that object protocol is not implemented',
                               types=(('left', left), ('right', right)), proof='divmod operand special-method protocol')
    if tags <= INTEGRAL:
        return TupleType(('int', 'int'))
    if tags <= NUMERIC:
        return TupleType(('float', 'float'))
    return 'none'


def analyze(model, plan, node, arguments, keywords, *, factory, method=False):
    from .native_classes import shape
    if binding_error(arguments, keywords, method=method):
        return factory('none')
    kinds = tuple(shape(value) for value in arguments)
    if None in kinds and not model.final:
        return factory()
    result = factory()
    outputs = [_kind(left, right, model.integer, node, method=method)
               for left, right in product(*(alternatives(kind) for kind in kinds))]
    if any(getattr(kind,'_native_builtin_singleton',False)for kind in outputs):
        model.builtin_singletons_used=True
    model.contribute(result, model.cell_for_kind(union_type(*outputs)), node)
    return result


def emit(emitter, node, arguments, keywords, wanted, *, method=False):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_classes import Expression, domain
    from .native_unions import project, union_kind
    error = binding_error(arguments, keywords, method=method)
    if error:
        return _error(emitter, node, wanted, _string(error) + '.to_owned()')

    def lower(left, right):
        if union_kind(left.kind):
            return Expression(project(left.kind, left.code, lambda kind, code:
                lower(Expression(f'({code}).clone()', kind), right).code), wanted)
        if union_kind(right.kind):
            return Expression(project(right.kind, right.code, lambda kind, code:
                lower(left, Expression(f'({code}).clone()', kind)).code), wanted)
        kind = _kind(left.kind, right.kind, emitter.model.integer, node, method=method)
        if getattr(kind,'_native_builtin_singleton',False):
            return Expression(emitter.coerce(Expression('NativeNotImplemented',kind),wanted,node),wanted)
        if kind == 'none':
            return _error(emitter, node, wanted,
                'format!("TypeError: unsupported operand type(s) for divmod(): \'{}\' and \'{}\'",'
                + _type_name(emitter, left, node) + ',' + _type_name(emitter, right, node) + ')')
        if kind.fields[0] == 'int':
            a, b = emitter.number(left), emitter.number(right)
            call = (f'({a}).divmod(&({b}))' if emitter.model.integer == 'bigint'
                    else f'native_divmod({a},{b})')
        else:
            emitter.model.divmod_float_required = True
            from .native_float_identity import enabled, wrap
            from .native_float_constructor import frame_value
            def number(value):
                # float_divmod converts an int operand with PyLong_AsDouble (OverflowError when too large).
                return emitter.scalar(value).code if domain(value.kind) == 'float' else frame_value(emitter, value, node)
            call = f'native_float_divmod({number(left)},{number(right)})'
            if enabled(emitter.model):
                # Under float identity both results are new float objects.
                pair = emitter.fresh()
                code = (f'{{let {pair}={emitter.at(call, node)};({wrap(emitter, pair + ".0", node)},'
                        f'{wrap(emitter, pair + ".1", node)})}}')
                return emitter.encoded(code, kind, wanted, node)
        code = emitter.at(call, node)
        return emitter.encoded(code, kind, wanted, node)
    return lower(*arguments)


def _method(name, kind):
    return name == '__divmod__' and all(part in NUMERIC for part in alternatives(kind))


def analyze_method(model, plan, node, receiver, arguments, keywords):
    from .native_classes import shape
    if not _method(node.func.attr, shape(receiver)):
        return None
    return analyze(model,plan,node,[receiver]+arguments,keywords,method=True,
                   factory=lambda tag=None:model.cell(plan,node,tag))


def emit_method(emitter, node, receiver, arguments, keywords, wanted):
    if not _method(node.func.attr, receiver.kind):
        return None
    return emit(emitter,node,[receiver]+arguments,keywords,wanted,method=True)
