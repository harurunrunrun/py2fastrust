"""PEP 695 type parameters and ``type`` statements that are never evaluated.

Python 3.14 evaluates annotations, type-parameter bounds/defaults and type
alias values lazily (PEP 649/695). When a type parameter name is read only
inside annotations, the generic function behaves exactly as the plain one at
run time. A ``type X = ...`` statement binds X to a TypeAliasType object
without evaluating its value; when X is read only inside annotations, the
statement has no observable effect for the native program.
"""
import ast


def _annotation_nodes(tree):
    """ids of every node inside an annotation (arguments, returns, AnnAssign)."""
    inside = set()
    for node in ast.walk(tree):
        parts = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            parts.append(node.returns)
            arguments = node.args
            for arg in arguments.posonlyargs + arguments.args + arguments.kwonlyargs + [arguments.vararg, arguments.kwarg]:
                if arg is not None:parts.append(arg.annotation)
        elif isinstance(node, ast.AnnAssign):parts.append(node.annotation)
        elif isinstance(node, ast.TypeAlias):parts.append(node.value)
        for part in parts:
            if part is not None:inside.update(id(child) for child in ast.walk(part))
    return inside


def _type_param_names(node):
    return {param.name for param in getattr(node, 'type_params', ())}


def inert_type_params(node):
    """A generic def whose type parameters are referenced only in annotations."""
    names = _type_param_names(node)
    if not names:return True
    annotations = _annotation_nodes(node)
    for child in ast.walk(node):
        if id(child) in annotations:continue
        if isinstance(child, ast.Name) and child.id in names and not isinstance(child.ctx, ast.Store):return False
    return True


def inert_type_alias(tree, node):
    """A `type X = ...` statement whose name is read only in annotations."""
    if not isinstance(node, ast.TypeAlias):return False
    name = node.name.id
    annotations = _annotation_nodes(tree)
    for child in ast.walk(tree):
        if id(child) in annotations or child is node.name:continue
        if isinstance(child, ast.Name) and child.id == name:return False
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and child.name == name:return False
    return True
