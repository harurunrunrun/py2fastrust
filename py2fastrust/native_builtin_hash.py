"""The builtin ``hash`` on int, bool, None and tuples of those.

These hashes do not depend on the hash secret, so they match CPython
exactly: integers reduce modulo 2**61-1 with -1 mapped to -2, None uses its
fixed constant and tuples combine their items with CPython's xxHash-based
tuple hash. str and bytes hashes depend on the per-process random seed and
NaN hashes on object identity, so those operands keep the diagnostic.
"""
import ast

INTEGERS = frozenset({'int', 'bool', 'int_bool'})


def _sites(model):
    if not hasattr(model, 'builtin_hash_sites'):model.builtin_hash_sites = {}
    return model.builtin_hash_sites


def _supported(kind):
    """None when supported, False when unresolved, else the rejected kind."""
    from .native_types import TupleType, TupleSequenceType
    from .native_types import EmptyType
    if kind is None:return False
    if kind in ('int', 'bool', 'none') or isinstance(kind, EmptyType):return None
    if isinstance(kind, TupleType):
        for child in kind.fields:
            result = _supported(child)
            if result is not None:return result
        return None
    if isinstance(kind, TupleSequenceType):return _supported(kind.element)
    return kind


def analyze(model, plan, node, environment):
    from .native_classes import ClassUnsupported, shape
    from .references import BuiltinIdentity
    function = node.func
    if not isinstance(function, ast.Name) or model.builtin_identity(plan, function, environment) != BuiltinIdentity('hash'):return None
    if node.keywords or len(node.args) != 1 or isinstance(node.args[0], ast.Starred):
        raise ClassUnsupported(node, 'hash() takes exactly one positional argument; other call shapes need the TypeError path', proof='hash signature')
    kind = shape(model.expression(plan, node.args[0], environment))
    rejected = _supported(kind)
    if rejected is False:
        if not model.final:return model.cell(plan, node)
        rejected = kind
    if rejected is not None:
        raise ClassUnsupported(node.args[0], 'hash() is implemented for int, bool, None and tuples of them; str and bytes hashes depend on the random hash seed, float NaN hashes on identity, and other types need their own hash or the TypeError path', types=(('argument 1', kind),), proof='hash argument type')
    _sites(model)[(plan.index, id(node))] = kind
    if not hasattr(model, 'builtin_hash_roots'):model.builtin_hash_roots = set()
    _roots(kind, model.builtin_hash_roots)
    return model.cell(plan, node, 'int')


def _roots(kind, roots):
    from .native_types import TupleType, TupleSequenceType, EmptyType
    if isinstance(kind, EmptyType):return
    if kind == 'bool':roots.add('native_cp_hash_integer')
    elif kind in INTEGERS:roots.add('native_cp_hash_native')
    elif kind == 'none':roots.add('native_cp_hash_none')
    else:
        roots.add('native_cp_hash_tuple')
        for child in kind.fields if isinstance(kind, TupleType) else (kind.element,):_roots(child, roots)


def _hash(emitter, kind, code, roots):
    from .native_types import TupleType, TupleSequenceType, EmptyType
    if isinstance(kind, EmptyType):return 'match ' + code + '{}'
    if kind == 'bool':
        roots.add('native_cp_hash_integer')
        return 'native_cp_hash_integer((' + code + ') as i128)'
    if kind in INTEGERS:
        roots.add('native_cp_hash_native')
        return 'native_cp_hash_native(&(' + code + '))'
    if kind == 'none':
        roots.add('native_cp_hash_none')
        return 'native_cp_hash_none()'
    roots.add('native_cp_hash_tuple')
    if isinstance(kind, TupleType):
        from .native_cpython_set_adapters import _canonical_field
        fields = [_hash(emitter, child, _canonical_field(code, len(kind.fields), index), roots) for index, child in enumerate(kind.fields)]
        return 'native_cp_hash_tuple([' + ','.join(fields) + '])'
    item = emitter.fresh()
    return 'native_cp_hash_tuple((' + code + ').iter().map(|' + item + '|' + _hash(emitter, kind.element, '(*' + item + ')', roots) + '))'


def emit(emitter, node):
    from .native_classes import Expression
    model = emitter.model
    sites = _sites(model)
    key = (emitter.plan.index, id(node))
    if key not in sites:return None
    before, value = emitter.capture(emitter.expression(node.args[0]))
    temp = emitter.fresh()
    hashed = _hash(emitter, sites[key], '(*' + temp + ')', set())
    result = 'NativeInt::from_i128((' + hashed + ') as i128)' if model.integer == 'bigint' else '((' + hashed + ') as NativeInt)'
    return Expression('{' + before + 'let ' + temp + '=&(' + value.code + ');' + result + '}', 'int')
