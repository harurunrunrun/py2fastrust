"""Check that global storage is initialized on every direct path to a read."""
import ast
from collections import defaultdict


class InitializationOrder:
    def __init__(self, unit, stores, binding_name):
        self.unit = unit
        nodes = {ordinal: node for node in ast.walk(unit.tree)
                 if (ordinal := unit.node_ordinals.get(id(node))) is not None}
        parents = {id(child): parent for parent in ast.walk(unit.tree) for child in ast.iter_child_nodes(parent)}
        self.bindings = {binding.node: binding for binding in unit.bindings if binding.role == 'load'}
        loads = defaultdict(list)
        for binding in self.bindings.values():
            if binding.owner == 0:
                loads[binding.name].append(binding)
        self.callers = {}
        for definition in unit.tree.body:
            if (not isinstance(definition, ast.FunctionDef) or definition.decorator_list
                    or definition.name.startswith('__')):
                continue
            name = binding_name(unit, definition)
            writes = stores.get(name, ())
            ordinal = unit.node_ordinals.get(id(definition))
            if len(writes) != 1 or writes[0].node != ordinal or writes[0].role != 'definition':
                continue
            callers = []
            for binding in loads[name]:
                read = nodes.get(binding.node)
                parent = parents.get(id(read))
                if not isinstance(read, ast.Name) or not isinstance(parent, ast.Call) or parent.func is not read:
                    break
                callers.append((binding.scope, id(read)))
            else:
                self.callers[unit.scope_for(definition).ordinal] = callers
        self.sequences = {}
        self.cache = {}

    def gate(self, plan, initializer, scope):
        key = plan.index, id(initializer)
        if key in self.sequences:
            return self.sequences[key]
        body = getattr(plan.node, 'body', None)
        if not isinstance(body, list) or initializer not in body:
            self.sequences[key] = None
            return None
        later = {id(node) for statement in body[body.index(initializer) + 1:] for node in ast.walk(statement)}
        gate = scope, later
        self.sequences[key] = gate
        return gate

    def proves(self, node, gate):
        if gate is None:
            return False
        binding = self.bindings.get(self.unit.node_ordinals.get(id(node)))
        if binding is None:
            return False
        scope, later = gate
        if binding.scope == scope:
            return id(node) in later
        key = id(later), binding.scope
        if key in self.cache:
            return self.cache[key]
        pending = [binding.scope]
        visited = set()
        # Every path to this body must cross a call after the assignment.
        # A cycle of direct callers cannot be entered without an outside edge.
        while pending:
            current = pending.pop()
            if current in visited:
                continue
            visited.add(current)
            callers = self.callers.get(current)
            if not callers:
                self.cache[key] = False
                return False
            pending.extend(caller for caller, site in callers if caller != scope or site not in later)
        self.cache[key] = True
        return True
