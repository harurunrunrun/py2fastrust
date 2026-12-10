"""Prove identity through original aliases and known builtin producers."""

import ast

from .native_types import alternatives


def _binding(model, node):
    if model.unit is None or not isinstance(node, ast.Name):
        return None
    return model.namespace.owners.get(model.unit.ordinal(node))


def _key(binding):
    return None if binding is None else (binding.owner, binding.name)


def _unwrap(model, plan, node):
    """Strip identity calls whose callee reads cannot affect either operand."""
    from .native_classes import shape

    wrapped = False
    while (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
           and len(node.args) == 1 and not isinstance(node.args[0], ast.Starred)
           and not node.keywords):
        site = model.callable_cells.sites.get((plan.index, id(node)))
        if site is None or site.errors:
            break
        kinds = alternatives(shape(site.callee))
        if not all(getattr(kind, '_native_identity_call', False) for kind in kinds):
            break
        wrapped, node = True, node.args[0]
    return node, wrapped


def _writes(model):
    cache = getattr(model, 'identity_binding_writes', None)
    if cache is None:
        nodes = {model.unit.ordinal(node): node for node in model.iter_nodes()}
        parents = getattr(model.unit, 'parents', None)
        if parents is None:
            parents = {id(child): node for node in nodes.values() for child in ast.iter_child_nodes(node)}
        cache = model.identity_binding_writes = {}
        for binding in model.iter_bindings():
            if binding.role != 'load':
                target = nodes.get(binding.node)
                cache.setdefault(_key(binding), []).append((binding.role, target, parents.get(id(target))))
    return cache


def _stable_binding(model, plan, binding):
    """Return the single initialization of a private local slot, if proved."""
    if binding is None or binding.owner != model.lexical.scope(plan):
        return None
    if model.module_owner(binding.owner) and (
            binding.name in model.namespace.active or getattr(model.unit, 'exec_units', None)):
        return None
    writes = _writes(model).get(_key(binding), ())
    if len(writes) != 1:
        return None
    role, target, statement = writes[0]
    if role == 'parameter':
        return target
    if role != 'store' or not isinstance(target, ast.Name):
        return None
    if not isinstance(statement, (ast.Assign, ast.AnnAssign)) or statement not in getattr(plan.node, 'body', ()):
        return None
    return statement


def _origin(model, plan, node):
    current, wrapped = _unwrap(model, plan, node)
    binding = _binding(model, current)
    seen = set()
    while binding is not None and _key(binding) not in seen:
        seen.add(_key(binding))
        store = _stable_binding(model, plan, binding)
        if not isinstance(store, (ast.Assign, ast.AnnAssign)) or store.value is None:
            break
        source, wraps = _unwrap(model, plan, store.value)
        source_binding = _binding(model, source)
        if isinstance(source, ast.Name) and _stable_binding(model, plan, source_binding) is None:
            break
        current, binding, wrapped = source, source_binding, wrapped or wraps
    return current, binding, wrapped


def _integer_literal(node):
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub))
            and isinstance(node.operand, ast.Constant) and type(node.operand.value) is int):
        return -node.operand.value if isinstance(node.op, ast.USub) else node.operand.value
    return None


def _builtin_call(model, plan, node, name):
    from .native_classes import shape
    from .native_type_objects import BuiltinClass
    from .references import BuiltinIdentity

    site = model.callable_cells.sites.get((plan.index, id(node)))
    identity = BuiltinIdentity(name)
    if site is not None:
        target = shape(site.callee)
        return ((isinstance(target, BuiltinClass) and target.name == name)
                or getattr(target, 'targets', ()) == (identity,))
    return isinstance(node.func, ast.Name) and model.builtin_identity(plan, node.func, {}) == identity


def _parsed_int(model, plan, node):
    """The exact builtin uses a fresh PyLong for text outside the small-int cache."""
    from .native_classes import shape

    if not isinstance(node, ast.Call) or len(node.args) != 1 or node.keywords:
        return False
    argument = model.records.get((plan.index, id(node.args[0])))
    return (argument is not None
            and all(kind in {'str', 'bytes'} for kind in alternatives(shape(argument)))
            and _builtin_call(model, plan, node, 'int'))


def _text_producer(model, plan, node, kind):
    if not isinstance(node, ast.Call) or node.args or node.keywords:
        return False
    if kind == 'str':
        return _builtin_call(model, plan, node, 'input')
    if not isinstance(node.func, ast.Attribute) or node.func.attr != 'encode':
        return False
    from .native_classes import shape
    receiver = model.records.get((plan.index, id(node.func.value)))
    encoding = getattr(model, 'utf8_encoding_sites', {}).get((plan.index, id(node)))
    return receiver is not None and shape(receiver) == 'str' and encoding is not None and encoding.failure is None


def _text_identity(left, right):
    """Independent input/UTF-8 objects can coincide only in CPython's singleton caches."""
    if left.kind == 'bytes':
        return f'({left.code}.len()<=1&&{left.code}=={right.code})'
    text = f'{left.code}.as_str()'
    # In valid UTF-8, these are exactly empty strings and one Latin-1
    # character. Longer input strings have distinct object identities.
    return f'(matches!({text}.as_bytes(),[]|[_]|[0xc2..=0xc3,_])&&{text}=={right.code}.as_str())'


def comparison(emitter, node, index, operator, left, right):
    """Return a bool expression only when the compared provenance is proved."""
    if not isinstance(operator, (ast.Is, ast.IsNot)) or emitter.model.unit is None:
        return None
    if index and not isinstance(node.ops[index - 1], (ast.Is, ast.IsNot)):
        # A previous link may have run user code or dropped a distinct object
        # after retaining our left operand and before the next binding read.
        return None
    model, plan = emitter.model, emitter.plan
    from .native_fixed_tuple_identity import comparison as tuple_identity
    def allowed(binding):
        return not model.module_owner(binding.owner) or (
            binding.name not in model.namespace.active and not getattr(model.unit,'exec_units',None))
    fixed = tuple_identity(model, model.unit, node, index, operator, left, right, allowed=allowed)
    if fixed is not None:
        return fixed
    first = node.left if index == 0 else node.comparators[index - 1]
    second = node.comparators[index]
    a, a_binding, a_wrapped = _origin(model, plan, first)
    b, b_binding, b_wrapped = _origin(model, plan, second)
    text_kinds = {'str', 'bytes'}
    text_only = all(kind in text_kinds for value in (left,right) for kind in alternatives(value.kind))
    if not (a_wrapped or b_wrapped or text_only):
        return None
    if a is b or a_binding is not None and _key(a_binding) == _key(b_binding):
        same = 'true'
    elif left.kind == right.kind and left.kind in text_kinds:
        if not all(_text_producer(model, plan, operand, left.kind) for operand in (a,b)):
            return None
        same = _text_identity(left, right)
    elif left.kind != 'int' or right.kind != 'int':
        return None
    else:
        x, y = _integer_literal(a), _integer_literal(b)
        if x is not None and y is not None:
            if x == y and not -5 <= x <= 256:
                return None
            same = str(x == y).lower()
        elif (x is not None or _parsed_int(model, plan, a)) and (y is not None or _parsed_int(model, plan, b)):
            low, high = emitter.literal(-5), emitter.literal(256)
            same = f'({left.code}=={right.code}&&{left.code}>={low}&&{left.code}<={high})'
        else:
            return None
    return f'!({same})' if isinstance(operator, ast.IsNot) else same
