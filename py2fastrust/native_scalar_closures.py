"""Nested functions that never escape, called as ordinary scalar functions.

A nested ``def`` placed directly in the body of a module-level function, with
no ``nonlocal``/``global`` statement, no nested definitions or decorators,
whose name is bound only by that ``def`` and only ever called directly, cannot
be observed as a function object. Each call reads the enclosing bindings it
uses when the call is made, exactly as reading the closure cells does, so the
scalar path passes those bindings as implicit call arguments.
"""
import ast


def _calls_only(unit, scope, name):
    """Every load of ``name`` bound in ``scope`` is the callee of a call."""
    parents = {}
    for parent in ast.walk(unit.tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent
    for node in ast.walk(unit.tree):
        if not isinstance(node, ast.Name) or node.id != name:continue
        binding = _binding(unit, node)
        if binding is None or binding.owner != scope:continue
        if isinstance(node.ctx, ast.Load):
            parent = parents.get(id(node))
            if not (isinstance(parent, ast.Call) and parent.func is node):return False
        else:return False
    return True


def _binding(unit, node):
    try:ordinal = unit.ordinal(node)
    except (KeyError, AttributeError):return None
    index = unit.__dict__.get('_native_closure_bindings')
    if index is None:
        index = unit.__dict__['_native_closure_bindings'] = {binding.node: binding for binding in unit.bindings}
    return index.get(ordinal)


def lifted(unit):
    """Map each liftable nested FunctionDef to its enclosing FunctionDef.

    None when some nested function in the program is not liftable.
    """
    cached = unit.__dict__.get('_native_lifted_closures', False)
    if cached is not False:return cached
    result = {}
    for enclosing in unit.tree.body:
        if not isinstance(enclosing, ast.FunctionDef):continue
        scope = unit.definition_scopes.get(id(enclosing))
        for node in ast.walk(enclosing):
            if node is enclosing or not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            if isinstance(node, ast.Lambda):continue
            if not isinstance(node, ast.FunctionDef) or node not in enclosing.body:
                result = None
                break
            if (node.decorator_list or getattr(node, 'type_params', ()) or node.args.vararg or node.args.kwarg
                    or any(isinstance(part, (ast.Nonlocal, ast.Global, ast.FunctionDef, ast.AsyncFunctionDef,
                                             ast.ClassDef, ast.Lambda, ast.Yield, ast.YieldFrom, ast.Await))
                           for part in ast.walk(node) if part is not node)):
                result = None
                break
            definitions = [statement for statement in enclosing.body
                           if isinstance(statement, ast.FunctionDef) and statement.name == node.name]
            if len(definitions) != 1 or not _calls_only(unit, scope, node.name):
                result = None
                break
            if any(isinstance(target, ast.Name) and target.id == node.name
                   for statement in ast.walk(enclosing) if isinstance(statement, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.For, ast.With, ast.Import, ast.ImportFrom))
                   for target in ast.walk(statement) if isinstance(target, ast.Name) and isinstance(target.ctx, ast.Store)):
                result = None
                break
            result[node] = enclosing
        if result is None:break
    unit.__dict__['_native_lifted_closures'] = result
    return result


def enclosing_scope(unit, function_node):
    """The scope ordinal whose bindings a lifted function reads implicitly."""
    mapping = lifted(unit) or {}
    enclosing = mapping.get(function_node)
    return None if enclosing is None else unit.definition_scopes.get(id(enclosing))
