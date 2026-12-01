"""List parameters that a source function only indexes, item-stores or forwards.

Such a parameter may borrow its caller's list mutably for the call: the
function can replace items but never changes the length, rebinds the name,
iterates over the list or lets it escape. Analysis and emission share this
syntactic proof so that a list kept unique by it always has a borrow to use.
"""
import ast


def _uses(function, name):
    """Every node that mentions `name` in the function, or None if a nested scope does."""
    found = []
    for statement in function.body:
        for node in ast.walk(statement):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
                                 ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                if any(isinstance(part, ast.Name) and part.id == name for part in ast.walk(node)):
                    return None
            if isinstance(node, ast.Name) and node.id == name:
                found.append(node)
    return found


def _module_functions(unit):
    found = {}
    for statement in unit.tree.body:
        if isinstance(statement, ast.FunctionDef):
            found.setdefault(statement.name, []).append(statement)
    return {name: nodes[0] for name, nodes in found.items() if len(nodes) == 1}


def _plain_parameters(function):
    arguments = function.args
    if arguments.vararg or arguments.kwarg or arguments.kwonlyargs or function.decorator_list:
        return ()
    return tuple(argument.arg for argument in arguments.posonlyargs + arguments.args)


def writable_parameters(unit):
    """{function ordinal: frozenset(parameter names)} for borrowable, written lists."""
    cached = unit.__dict__.get('_native_writable_parameters')
    if cached is not None:
        return cached
    functions = _module_functions(unit)
    parents = {}
    for function in functions.values():
        for parent in ast.walk(function):
            for child in ast.iter_child_nodes(parent):
                parents[id(child)] = parent
    eligible, stores, forwards = {}, {}, {}
    for function in functions.values():
        for name in _plain_parameters(function):
            uses = _uses(function, name)
            if uses is None:
                continue
            valid, written, passed = True, False, []
            for node in uses:
                parent = parents.get(id(node))
                if isinstance(node.ctx, ast.Load) and isinstance(parent, ast.Subscript) and parent.value is node \
                        and not isinstance(parent.slice, ast.Slice):
                    if isinstance(parent.ctx, ast.Store):
                        holder = parents.get(id(parent))
                        if isinstance(holder, (ast.Tuple, ast.List)):
                            holder = parents.get(id(holder))
                        if not (isinstance(holder, ast.AugAssign) and holder.target is parent
                                or isinstance(holder, ast.Assign) and len(holder.targets) == 1):
                            valid = False
                            break
                        written = True
                    elif not isinstance(parent.ctx, ast.Load):
                        valid = False
                        break
                    continue
                if (isinstance(node.ctx, ast.Load) and isinstance(parent, ast.Call) and node in parent.args
                        and not parent.keywords and isinstance(parent.func, ast.Name)):
                    if parent.func.id == 'len' and parent.func.id not in functions and len(parent.args) == 1:
                        continue
                    callee = functions.get(parent.func.id)
                    if callee is not None and not any(isinstance(item, ast.Starred) for item in parent.args):
                        position = parent.args.index(node)
                        parameters = _plain_parameters(callee)
                        if position < len(parameters):
                            passed.append((callee, parameters[position]))
                            continue
                valid = False
                break
            if valid:
                key = (id(function), name)
                eligible[key] = function
                stores[key] = written
                forwards[key] = passed
    # A forwarded list is written when the callee's parameter is; any
    # forward into an ineligible parameter would need a different borrow.
    # Every caller must be able to lend its argument: a parameter of the
    # calling function that is passed on must itself be borrowable, and a
    # function referenced other than by a direct positional call is not.
    owners = {}
    for function in functions.values():
        for node in ast.walk(function):
            owners[id(node)] = function
    tree_parents = {id(child): parent for parent in ast.walk(unit.tree) for child in ast.iter_child_nodes(parent)}
    calls = []
    for node in ast.walk(unit.tree):
        if not (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in functions):
            continue
        callee = functions[node.id]
        call = tree_parents.get(id(node))
        if (not isinstance(call, ast.Call) or call.func is not node or call.keywords
                or any(isinstance(item, ast.Starred) for item in call.args)):
            for name in _plain_parameters(callee):
                eligible.pop((id(callee), name), None)
            continue
        calls.append((owners.get(id(call)), callee, call))
    changed = True
    while changed:
        changed = False
        for caller, callee, call in calls:
            parameters = _plain_parameters(callee)
            for position, item in enumerate(call.args[:len(parameters)]):
                target = (id(callee), parameters[position])
                if (target in eligible and caller is not None and isinstance(item, ast.Name)
                        and item.id in _plain_parameters(caller) and (id(caller), item.id) not in eligible):
                    del eligible[target]
                    changed = True
        for key in list(eligible):
            for callee, parameter in forwards[key]:
                target = (id(callee), parameter)
                if target not in eligible:
                    del eligible[key]
                    changed = True
                    break
                if stores[target] and not stores[key]:
                    stores[key] = True
                    changed = True
    result = {}
    for (identity, name), function in eligible.items():
        if stores[(identity, name)]:
            result.setdefault(unit.ordinal(function), set()).add(name)
    result = {key: frozenset(names) for key, names in result.items()}
    unit.__dict__['_native_writable_parameters'] = result
    return result


def module_reads(unit, function):
    """Names this function or its module-function callees may load from the module."""
    cache = unit.__dict__.setdefault('_native_module_reads', {})
    if id(function) in cache:
        return cache[id(function)]
    functions = _module_functions(unit)
    names, seen, pending = set(), set(), [function]
    while pending:
        node = pending.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        for part in ast.walk(node):
            if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Load):
                names.add(part.id)
                callee = functions.get(part.id)
                if callee is not None:
                    pending.append(callee)
    cache[id(function)] = frozenset(names)
    return cache[id(function)]


def _tree_parents(unit):
    cached = unit.__dict__.get('_native_tree_parents')
    if cached is None:
        cached = {id(child): parent for parent in ast.walk(unit.tree) for child in ast.iter_child_nodes(parent)}
        unit.__dict__['_native_tree_parents'] = cached
    return cached


def _named(node, name):
    return any(isinstance(part, ast.Name) and part.id == name for part in ast.walk(node))


def _plain_dict_uses(unit, name):
    """Every load of the module name indexes it, tests membership, takes its
    length or calls a method on it, so no second name refers to the dict."""
    parents = _tree_parents(unit)
    for node in ast.walk(unit.tree):
        if not (isinstance(node, ast.Name) and node.id == name):
            continue
        if not isinstance(node.ctx, ast.Load):
            if isinstance(node.ctx, ast.Store) and isinstance(parents.get(id(node)), (ast.Assign, ast.AnnAssign)):
                continue
            return False
        parent = parents.get(id(node))
        if isinstance(parent, ast.Subscript) and parent.value is node:
            continue
        if isinstance(parent, ast.Compare) and node in parent.comparators:
            continue
        if isinstance(parent, ast.Attribute) and isinstance(parents.get(id(parent)), ast.Call):
            continue
        if (isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name) and parent.func.id in {'len', 'sorted', 'print'}
                and node in parent.args):
            continue
        if isinstance(parent, (ast.For, ast.comprehension)) and parent.iter is node:
            continue
        return False
    return True


def dict_lend_safe(unit, call, name):
    """A call may borrow the module dict `name` mutably: no enclosing loop or
    comprehension iterates it, and the rest of the evaluated statement or
    header does not hold a borrow of it."""
    if unit is None or not isinstance(call, ast.Call) or not _plain_dict_uses(unit, name):
        return False
    parents = _tree_parents(unit)
    child, node = call, parents.get(id(call))
    scope = None
    while node is not None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            break
        if isinstance(node, (ast.For, ast.AsyncFor)) and child is not node.iter and _named(node.iter, name):
            return False
        if isinstance(node, ast.comprehension) and _named(node.iter, name):
            return False
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            if any(_named(generator.iter, name) for generator in node.generators):
                return False
        if scope is None and isinstance(node, ast.stmt):
            # Compound statements evaluate their header apart from the body.
            scope = child if isinstance(node, (ast.If, ast.While, ast.For, ast.AsyncFor, ast.With, ast.Try, ast.Match)) else node
        child, node = node, parents.get(id(node))
    if scope is None:
        return False
    return not any(isinstance(part, ast.Name) and part.id == name for part in ast.walk(scope)
                   if not _within(part, call, parents))


def _within(node, ancestor, parents):
    while node is not None:
        if node is ancestor:
            return True
        node = parents.get(id(node))
    return False
