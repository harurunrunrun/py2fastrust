"""Plain name assignments whose source name is never read again.

`target = source` with both plain local names normally makes the two names
aliases of one list, which selects shared list storage. When no path from the
assignment reads `source` before rebinding it, the source binding is dead and
the assignment is a transfer: no later operation can observe the second name.

The analysis is syntactic and conservative. A name is treated as live when it
is read before a definite rebinding on any path, when a jump, raise, try,
with, match or nested scope could reach a read, when another scope can read it
(globals read by functions, cells), or when the scope can inspect its
namespace (locals, vars, eval, exec, dir, globals).
"""
import ast

READ, WRITE, NONE, JUMP = 'read', 'write', 'none', 'jump'
_OBSERVERS = {'locals', 'vars', 'eval', 'exec', 'dir', 'globals', 'breakpoint', '__import__'}
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def _loads(node, name):
    """Any read of `name` in `node`, including reads from nested scopes."""
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id == name and not isinstance(child.ctx, ast.Store):return True
        if isinstance(child, (ast.Global, ast.Nonlocal)) and name in child.names:return True
    return False


def _loop_jumps(node):
    """break/continue that leave `node` toward an enclosing loop of this scope.

    A jump binds to its innermost loop, so only a loop's else clause can jump
    past the loop itself."""
    pending = list(node.orelse) if isinstance(node, (ast.For, ast.While)) else [node]
    while pending:
        child = pending.pop()
        if isinstance(child, (ast.Break, ast.Continue)):return True
        if isinstance(child, (ast.For, ast.While)):
            pending.extend(child.orelse);continue
        if isinstance(child, _SCOPES):continue
        pending.extend(ast.iter_child_nodes(child))
    return False


def _effect(statement, name):
    """First effect of one statement on `name` along every path through it.

    WRITE also stands for leaving the scope (return, raise), after which the
    local binding is never read again in this frame."""
    if _loads(statement, name):
        return _compound(statement, name) if isinstance(statement, (ast.Assign, ast.AnnAssign, ast.If, ast.For, ast.While)) and not _loop_jumps(statement) else READ
    # A jump to the enclosing loop reaches its back edge or exit, which the
    # caller checks; it only stops a later rebinding from counting.
    if _loop_jumps(statement):return JUMP
    if isinstance(statement, (ast.Return, ast.Raise)):return WRITE
    return _compound(statement, name)


def _compound(statement, name):
    if isinstance(statement, ast.Assign):
        if _loads(statement.value, name):return READ
        if any(_loads(target, name) for target in statement.targets):return READ
        if any(isinstance(target, ast.Name) and target.id == name for target in statement.targets):return WRITE
        return NONE
    if isinstance(statement, (ast.AugAssign, ast.Delete)):return READ if _loads(statement, name) or _stores(statement, name) else NONE
    if isinstance(statement, ast.AnnAssign):
        if statement.value is not None and _loads(statement.value, name):return READ
        if _loads(statement.target, name):return READ
        return WRITE if statement.value is not None and isinstance(statement.target, ast.Name) and statement.target.id == name else NONE
    if isinstance(statement, ast.If):
        if _loads(statement.test, name):return READ
        first, second = _sequence(statement.body, name), _sequence(statement.orelse, name)
        if READ in (first, second):return READ
        return WRITE if first == second == WRITE else NONE
    if isinstance(statement, (ast.For, ast.While)):
        # Every iteration starts the body afresh, so a body that rebinds the
        # name before reading it reads only its own binding. The body may run
        # zero times, so a rebinding never counts.
        header = (statement.iter, statement.target) if isinstance(statement, ast.For) else (statement.test,)
        if any(_loads(part, name) for part in header):return READ
        if isinstance(statement, ast.For) and _stores(statement.target, name):return READ
        if _sequence(statement.body, name) == READ or _sequence(statement.orelse, name) == READ:return READ
        return NONE
    if isinstance(statement, (ast.Expr, ast.Pass, ast.Assert, ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal)):
        return READ if _loads(statement, name) or _stores(statement, name) else NONE
    return READ


def _stores(node, name):
    return any(isinstance(child, ast.Name) and child.id == name for child in ast.walk(node)) or \
        any(isinstance(child, ast.alias) and (child.asname or child.name.split('.')[0]) == name for child in ast.walk(node))


def _scan(statements, name):
    """(effect, jumped): the first READ/WRITE, and whether a loop jump precedes it."""
    jumped = False
    for statement in statements:
        effect = _effect(statement, name)
        if effect == JUMP:jumped = True;continue
        if effect != NONE:return effect, jumped
    return NONE, jumped


def _sequence(statements, name):
    effect, jumped = _scan(statements, name)
    return NONE if effect == WRITE and jumped else effect


def _scope_unsafe(scope, name, module, tree):
    """Reads of `name` that do not follow this scope's statement order."""
    body_nodes = [child for statement in scope.body for child in ast.walk(statement)]
    if any(isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id in _OBSERVERS
           for child in ast.walk(tree)):return True
    for child in body_nodes:
        if isinstance(child, _SCOPES) and child is not scope and _loads(child, name):return True
    if module:
        # Functions anywhere in the module may read a global between statements.
        for child in ast.walk(tree):
            if isinstance(child, _SCOPES) and _loads(child, name):return True
    return False


def dead_sources(tree):
    """ids of `Assign` nodes `t = s` (plain names, t != s) after which `s` is dead."""
    result = set()
    scopes = [(tree, True)] + [(node, False) for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for scope, module in scopes:
        if not module and any(isinstance(child, (ast.Yield, ast.YieldFrom, ast.Await)) for child in ast.walk(scope)):continue
        _visit(scope.body, [], scope, module, tree, result)
    return result


def _visit(statements, outer, scope, module, tree, result):
    for index, statement in enumerate(statements):
        frame = outer + [(statements, index)]
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name)
                and isinstance(statement.value, ast.Name) and statement.value.id != statement.targets[0].id):
            name = statement.value.id
            if not _scope_unsafe(scope, name, module, tree) and _dead_after(frame, name, scope, module):
                result.add(id(statement))
        if isinstance(statement, _SCOPES):continue
        if isinstance(statement, (ast.Try, ast.With, ast.AsyncWith, ast.Match)) or type(statement).__name__ == 'TryStar':
            continue
        for field in ('body', 'orelse'):
            child = getattr(statement, field, None)
            if isinstance(child, list) and child and isinstance(statement, (ast.If, ast.For, ast.While)):
                _visit(child, frame + [(statement, field)], scope, module, tree, result)


def _dead_after(frame, name, scope, module):
    """No path from after frame[-1] reads `name` before rebinding it."""
    if not module:
        declared = {item for child in ast.walk(scope) if isinstance(child, (ast.Global, ast.Nonlocal)) for item in child.names}
        if name in declared:return False
    position = len(frame) - 1
    # A break/continue already passed leaves the fall-through order; a later
    # rebinding proves nothing until the loop it lands on has been checked.
    jumped = False
    while position >= 0:
        statements, index = frame[position]
        effect, jumps = _scan(statements[index + 1:], name)
        if effect == READ:return False
        if effect == WRITE and not jumped and not jumps:return True
        jumped = jumped or jumps
        if position == 0:return True
        owner, field = frame[position - 1]
        if isinstance(owner, (ast.For, ast.While)):
            if field == 'orelse':
                pass
            else:
                # Back edge: the loop header, then the body from the start.
                if isinstance(owner, ast.While) and _loads(owner.test, name):return False
                if isinstance(owner, ast.For):
                    if _loads(owner.iter, name):return False
                    if _loads(owner.target, name):return False
                    target_write = any(isinstance(child, ast.Name) and child.id == name for child in ast.walk(owner.target))
                else:target_write = False
                if not target_write:
                    again = _sequence(owner.body, name)
                    if again == READ:return False
                # Exit: the else clause, then what follows the loop.
                if _sequence(owner.orelse, name) == READ:return False
                jumped = False
        elif isinstance(owner, ast.If):
            pass
        else:return False
        position -= 2
    return True


def moved_value(generator, node, environment, value):
    """The source list of a dead `target = source`, taken out of its slot."""
    from .native import _Binding, _Expression
    from .native_nested_lists import SharedListType
    unit = getattr(generator, 'source_unit', None)
    if unit is None or not isinstance(node.value, ast.Name):return None
    dead = getattr(unit, '_native_dead_moves', None)
    if dead is None:
        dead = dead_sources(unit.tree)
        try:object.__setattr__(unit, '_native_dead_moves', dead)
        except (AttributeError, TypeError):pass
    if id(node) not in dead:return None
    binding = environment.get(node.value.id)
    if (not isinstance(binding, _Binding) or binding.kind != value.kind or isinstance(value.kind, SharedListType)
            or not (isinstance(value.kind, str) and value.kind.startswith('list_'))):return None
    # A borrowed or mutable parameter slot is the caller's list, not this frame's.
    if binding.slot in getattr(generator, 'borrowed_slots', ()) or binding.slot in getattr(generator, 'mutable_parameter_slots', ()):
        return None
    return _Expression(f"std::mem::take(&mut {binding.slot})", value.kind, owned=True)
