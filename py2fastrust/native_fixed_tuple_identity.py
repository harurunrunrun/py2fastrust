"""Lexical identity proofs for fixed tuples stored as native Rust fields."""
import ast

from .native_types import TupleType, alternatives


_NO_ALIAS = object()


def _key(binding):
    return binding.owner, binding.name


class Origins:
    def __init__(self, unit):
        self.unit = unit
        nodes = list(unit.iter_nodes() if hasattr(unit, 'iter_nodes') else ast.walk(unit.tree))
        by_ordinal = {unit.ordinal(node): node for node in nodes if id(node) in unit.node_ordinals}
        parents = {id(child): node for node in nodes for child in ast.iter_child_nodes(node)}
        self.bindings = {binding.node: binding for binding in unit.bindings}
        self.writes = {}
        for binding in unit.bindings:
            if binding.role != 'load':
                target = by_ordinal.get(binding.node)
                parent = parents.get(id(target))
                statement = parent
                while isinstance(statement, (ast.Tuple, ast.List, ast.Starred)):
                    statement = parents.get(id(statement))
                container = parents.get(id(statement))
                direct = isinstance(container, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef))
                self.writes.setdefault(_key(binding), []).append((binding, target, statement, direct, parent))

    def read(self, expression):
        if not isinstance(expression, ast.Name):
            return None
        ordinal = self.unit.node_ordinals.get(id(expression))
        return self.bindings.get(ordinal)

    def stable(self, binding, allowed):
        if binding is None or binding.scope != binding.owner or not allowed(binding):
            return None
        writes = self.writes.get(_key(binding), ())
        if len(writes) != 1:
            return None
        written, target, statement, direct, parent = writes[0]
        if written.scope != binding.owner:
            return None
        if written.role == 'parameter':
            return _NO_ALIAS
        if (written.role != 'store' or not isinstance(target, ast.Name) or not direct
                or not isinstance(statement, (ast.Assign, ast.AnnAssign))):
            return None
        return statement.value if parent is statement and statement.value is not None else _NO_ALIAS

    def origin(self, expression, allowed):
        seen = set()
        while isinstance(expression, ast.Name):
            binding = self.read(expression)
            stable = self.stable(binding, allowed)
            if binding is None or binding.scope != binding.owner:
                return None, None
            key = _key(binding)
            if key in seen:
                return None, None
            seen.add(key)
            if stable is None or stable is _NO_ALIAS:
                return key, None
            source = stable
            if isinstance(source, ast.Name) and self.stable(self.read(source), allowed) is None:
                return key, None
            expression = source
        return None, expression


def _fresh_tuple(node):
    # CPython folds all-constant tuples. A direct runtime load or call
    # prevents the compiler from turning the entire tuple into a constant.
    return isinstance(node, ast.Tuple) and any(isinstance(item, (ast.Name, ast.Call, ast.Attribute, ast.Subscript))
                                                for item in node.elts)


def comparison(cache_owner, unit, node, index, operator, left, right, *, allowed=None):
    if unit is None or not isinstance(operator, (ast.Is, ast.IsNot)):
        return None
    kinds = tuple(alternatives(value.kind) for value in (left, right))
    if not all(isinstance(part, TupleType) for sides in kinds for part in sides):
        return None
    left_sizes, right_sizes = ({len(part.fields) for part in sides} for sides in kinds)
    if left_sizes.isdisjoint(right_sizes):
        return str(isinstance(operator, ast.IsNot)).lower()
    if index and not isinstance(node.ops[index - 1], (ast.Is, ast.IsNot)):
        return None
    a = node.left if index == 0 else node.comparators[index - 1]
    b = node.comparators[index]
    if not hasattr(cache_owner, 'fixed_tuple_origins'):
        cache_owner.fixed_tuple_origins = Origins(unit)
    origins = cache_owner.fixed_tuple_origins
    if allowed is None:
        allowed = lambda binding: True
    left_name, left_source = origins.origin(a, allowed)
    right_name, right_source = origins.origin(b, allowed)
    if ((left_name is not None and left_name == right_name)
            or (left_source is not None and left_source is right_source)):
        same = True
    elif _fresh_tuple(left_source) and _fresh_tuple(right_source):
        same = False
    elif all(type(value.kind) is TupleType and not value.kind.fields for value in (left, right)):
        same = True
    else:
        return None
    return str(same != isinstance(operator, ast.IsNot)).lower()
