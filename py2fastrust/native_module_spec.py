"""Identity and presence of import specs for statically linked modules."""

import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class ModuleSpec:
    number: int


@dataclass(frozen=True)
class ModuleSpecType:
    _native_module_spec = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_owned_kinds = ()
    _native_kind_tag = 'module_spec'


SPEC = ModuleSpecType()


def uses_spec(unit):
    if any(binding.name == '__spec__' and binding.role == 'load' and unit.is_module_scope(binding.owner)
           for binding in unit.bindings):
        return True
    for node in ast.walk(unit.tree):
        if isinstance(node, ast.Attribute) and node.attr == '__spec__' and isinstance(node.ctx, ast.Load):
            return True
        if isinstance(node, ast.ImportFrom) and any(alias.name == '__spec__' for alias in node.names):
            return True
    return False


def comparison(operator, left, right):
    if not isinstance(operator, (ast.Is, ast.IsNot)) or SPEC not in (left.kind, right.kind):
        return None
    equal = f'({left.code})==({right.code})' if left.kind == right.kind else 'false'
    return f'!({equal})' if isinstance(operator, ast.IsNot) else equal
