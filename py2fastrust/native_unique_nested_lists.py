"""Prove that fresh numeric rows never escape their unique outer vector."""
import ast


def allocations(solver):
    from .native_constraints import Allocation, value
    from .native_types import ListType
    from .native_scalar_effects import scalar_rhs,SCALARS
    from .references import BuiltinIdentity

    unit = solver.graph.unit
    observers = {'globals', 'locals', 'vars', 'eval', 'exec', 'compile'}
    if any(fact.identity.unknown or fact.identity.unbound
            or any(getattr(identity, 'name', None) in observers for identity in fact.identity.alternatives)
            for fact in solver.calls.values()):
        solver.row_views = solver.mutable_row_views = frozenset()
        return frozenset()
    parents = {id(child): parent for parent in ast.walk(unit.tree) for child in ast.iter_child_nodes(parent)}
    bindings = {row.node: row for row in unit.bindings}
    uses = {}
    ambiguous = set()
    groups = list(solver.records.values())
    groups.extend(item for state in solver.headers.values() for item in state.values())
    for item in groups:
        members = solver.provenance(item).alternatives
        if len(members) != 1:
            ambiguous.update(part for part in members if isinstance(part, Allocation))
    for (context, site), item in solver.records.items():
        for part in solver.provenance(item).alternatives:
            if isinstance(part, Allocation):
                uses.setdefault(part, []).append((context, solver.graph.nodes[site]))

    def kind(context,node):
        return solver.kind(solver.records.get((context,unit.ordinal(node)),value(None)))

    def owner(context,node):
        if not isinstance(kind(context,node),ListType):return False
        if isinstance(node,ast.Name):return True
        return(isinstance(node,ast.Subscript)and not isinstance(node.slice,ast.Slice)
               and owner(context,node.value)and scalar(context,node.slice))

    def scalar(context, node):
        def read(child):
            return(not isinstance(child.slice,ast.Slice)and owner(context,child.value)
                   and scalar(context,child.slice))
        return scalar_rhs(node,lambda child:kind(context,child),read=read)

    def builtin(context, call, name):
        fact = solver.calls.get((context, unit.ordinal(call)))
        return (fact is not None and not fact.identity.unknown and not fact.identity.unbound
            and fact.identity.alternatives == {BuiltinIdentity(name)})

    def length(context, node):
        parent = parents.get(id(node))
        return (isinstance(parent, ast.Call) and parent.args == [node]
            and not parent.keywords and builtin(context, parent, 'len'))

    from .native_types import TupleType
    def row_item(item):
        # Scalars, or immutable tuples of scalars: neither can alias a row.
        return item in SCALARS or (isinstance(item,TupleType)and item.fields
                                   and all(field in SCALARS for field in item.fields))
    def item_value(context,node):
        if isinstance(node,ast.Tuple)and isinstance(node.ctx,ast.Load):
            return all(scalar(context,element)for element in node.elts)
        return scalar(context,node)

    def inside(loop, node):
        return any(node is part for statement in loop.body for part in ast.walk(statement))

    def named(context, node, name):
        # The expression's value is exactly this builtin object.
        item = solver.records.get((context, unit.ordinal(node)))
        found = None if item is None else solver.provenance(item)
        return (found is not None and not found.unknown and not found.unbound
                and found.alternatives == {BuiltinIdentity(name)})

    def consumed_text(context, call):
        # map(str, row) consumed at once by a join call: no lazy iterator survives.
        if not builtin(context, call, 'map') or len(call.args) != 2 or call.keywords:
            return False
        if not named(context, call.args[0], 'str'):
            return False
        join = parents.get(id(call))
        return (isinstance(join, ast.Call) and join.args == [call] and not join.keywords
                and isinstance(join.func, ast.Attribute) and join.func.attr == 'join'
                and kind(context, join.func.value) == 'str')

    from .native_constraints import MethodValue
    from .native_immediate_generators import CONSUMERS
    comprehensions = {unit.definition_scopes[id(node)]: node for node in ast.walk(unit.tree)
                      if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
                      and id(node) in unit.definition_scopes}

    def consumed(context, generator):
        # The generator runs to completion inside the call that receives it.
        call = parents.get(id(generator))
        if not isinstance(call, ast.Call) or call.args != [generator] or call.keywords:
            return False
        fact = solver.calls.get((context, unit.ordinal(call)))
        if fact is None or fact.identity.unknown or fact.identity.unbound or not fact.identity.alternatives:
            return False
        return all(isinstance(part, BuiltinIdentity) and part.name in CONSUMERS
                   or isinstance(part, MethodValue) and part.name == 'join'
                   and not part.receiver.unknown and not part.receiver.unbound
                   and part.receiver.alternatives == {'str'}
                   for part in fact.identity.alternatives)

    def inline(context, row):
        # Reads in comprehensions that finish before their statement does
        # behave like reads in the owner scope.
        scope = row.scope
        while scope != row.owner:
            node = comprehensions.get(scope)
            if node is None or isinstance(node, ast.GeneratorExp) and not consumed(context, node):
                return False
            scope = unit.scopes[scope].parent
        return True

    from .native_constraints import FunctionValue
    from .native_mutable_arguments import writable_parameters
    writable = writable_parameters(unit)

    def lent(context, node, parent):
        if (not isinstance(parent, ast.Call) or parent.keywords or node not in parent.args
                or any(isinstance(item, ast.Starred) for item in parent.args)):
            return False
        fact = solver.calls.get((context, unit.ordinal(parent)))
        if fact is None or fact.identity.unknown or fact.identity.unbound or len(fact.identity.alternatives) != 1:
            return False
        target = next(iter(fact.identity.alternatives))
        if not isinstance(target, FunctionValue):
            return False
        definition = solver.graph.nodes.get(target.definition)
        if not isinstance(definition, ast.FunctionDef):
            return False
        position = parent.args.index(node)
        parameters = definition.args.posonlyargs + definition.args.args
        return (position < len(parameters) and parameters[position].arg in writable.get(target.definition, ())
                and all(item is node or scalar(context, item) for item in parent.args))

    stores_by_name = {}
    for binding in unit.bindings:
        if binding.role not in {'load', 'parameter'}:
            stores_by_name.setdefault((binding.owner, binding.name), []).append(binding)

    def global_owner(row):
        # A module name with exactly one binding, a top-level assignment: every
        # function read that succeeds observes that one list.
        found = stores_by_name.get((row.owner, row.name), ())
        if row.owner != 0 or len(found) != 1:
            return False
        statement = next((item for item in unit.tree.body if isinstance(item, ast.Assign)
                          and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name)
                          and unit.ordinal(item.targets[0]) == found[0].node), None)
        node = None if statement is None else statement.targets[0]
        return node is not None

    def plain_calls(loop):
        # Every call in the body is a builtin or a builtin method, so no source
        # function can run while the row is being walked.
        for statement in loop.body:
            for call in ast.walk(statement):
                if not isinstance(call, ast.Call):
                    continue
                facts = [fact for (context, site), fact in solver.calls.items() if site == unit.ordinal(call)]
                if not facts or any(fact.identity.unknown or fact.identity.unbound or not fact.identity.alternatives
                                    or not all(isinstance(part, (BuiltinIdentity, MethodValue))
                                               for part in fact.identity.alternatives) for fact in facts):
                    return False
        return True

    proved, views, mutable = set(), set(), set()
    for root in solver.allocations.values():
        shape=solver.kind(value(root))
        if(root.category!='list'or not isinstance(shape,ListType)
           or not isinstance(shape.element,ListType)or not row_item(shape.element.element)):
            continue
        if root in solver.shared_references or root in ambiguous:
            continue
        creation = solver.graph.nodes[root.site[1]]
        assignment = parents.get(id(creation))
        if (not isinstance(assignment, ast.Assign) or assignment.value is not creation
                or len(assignment.targets) != 1 or not isinstance(assignment.targets[0], ast.Name)):
            continue
        binding_name = unit.name_for(assignment.targets[0])
        if not isinstance(creation,(ast.ListComp,ast.List)):
            continue
        children = solver.provenance(solver.field(root, 'element')).alternatives
        if (not children or not all(isinstance(child, Allocation) and child.category == 'list'
                and child not in solver.shared_references for child in children)):
            continue
        fresh_nodes = {id(creation.elt)} if isinstance(creation, ast.ListComp) else {id(child) for child in creation.elts}
        if any(id(solver.graph.nodes[child.site[1]]) not in fresh_nodes for child in children):
            continue
        valid = True
        rows, mutations, iterations, walks, stores, lends = set(), set(), [], [], set(), []
        remote = []
        for context, node in uses.get(root, ()):
            if node is creation:
                continue
            row = bindings.get(unit.ordinal(node))
            parent = parents.get(id(node))
            if (not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load)
                    or row is None):
                valid = False
                break
            if not inline(context, row):
                # A function reading the module binding only indexes a row;
                # the checks after the walk keep every row write in module code.
                if not global_owner(row) or not (
                        isinstance(parent, ast.Subscript) and parent.value is node
                        and isinstance(parent.ctx, ast.Load) and scalar(context, parent.slice)):
                    valid = False
                    break
                remote.append(node)
            if length(context, node):
                continue
            if (isinstance(parent, ast.For) and parent.iter is node and not parent.orelse
                    and isinstance(parent.target, ast.Name)):
                # `for row in rows`: the row name is a read-only view inside
                # this body; every read of it is checked below.
                walks.append(parent)
                iterations.append(parent)
                continue
            if (not isinstance(parent, ast.Subscript) or parent.value is not node
                    or not isinstance(parent.ctx, ast.Load) or not scalar(context, parent.slice)):
                valid = False
                break
            rows.add(id(parent))
        if not valid:
            continue

        def view(context, node, parent):
            if (not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load)
                    or not any(unit.name_for(loop.target) == unit.name_for(node) and inside(loop, node)
                               for loop in walks)):
                return False
            if isinstance(parent, ast.For) and parent.iter is node:
                iterations.append(parent)
                return True
            if length(context, node):
                return True
            if (isinstance(parent, (ast.If, ast.While, ast.IfExp)) and parent.test is node
                    or isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.Not)):
                return True
            if (isinstance(parent, ast.Subscript) and parent.value is node
                    and isinstance(parent.ctx, ast.Load) and scalar(context, parent.slice)):
                return True
            if (isinstance(parent, ast.Subscript) and parent.value is node
                    and isinstance(parent.ctx, ast.Store) and scalar(context, parent.slice)):
                # An item store replaces one scalar in place; the row keeps its
                # length, so the walk over the rows stays valid.
                statement = parents.get(id(parent))
                if (isinstance(statement, ast.AugAssign) or isinstance(statement, ast.Assign)
                        and statement.targets == [parent]) and scalar(context, statement.value):
                    stores.update(unit.ordinal(loop) for loop in walks
                                  if unit.name_for(loop.target) == unit.name_for(node) and inside(loop, node))
                    return True
                return False
            if lent(context, node, parent):
                # A source function borrows the row mutably for the call and
                # only replaces its items (native_mutable_arguments).
                lends.append(parent)
                stores.update(unit.ordinal(loop) for loop in walks
                              if unit.name_for(loop.target) == unit.name_for(node) and inside(loop, node))
                return True
            if isinstance(parent, ast.Call) and parent.args == [node] and not parent.keywords:
                return any(builtin(context, parent, name) for name in ('sum', 'min', 'max'))
            if isinstance(parent, ast.Call) and len(parent.args) == 2 and parent.args[1] is node:
                return consumed_text(context, parent)
            if isinstance(parent, ast.Starred):
                call = parents.get(id(parent))
                return isinstance(call, ast.Call) and named(context, call.func, 'print')
            return False

        remote_writes = []
        for child in children:
            for context, node in uses.get(child, ()):
                if id(node) in fresh_nodes:
                    continue
                if (context[0] is not None and isinstance(node, ast.Name)
                        and node.id in writable.get(context[0], ())):
                    # Inside a callee the borrowed parameter only indexes,
                    # item-stores and forwards the row (native_mutable_arguments).
                    continue
                parent = parents.get(id(node))
                if id(node) not in rows:
                    if not view(context, node, parent):
                        valid = False
                        break
                    continue
                if isinstance(parent, ast.For) and parent.iter is node:
                    iterations.append(parent)
                elif length(context, node):
                    continue
                elif (isinstance(parent, (ast.If, ast.While, ast.IfExp)) and parent.test is node
                        or isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.Not)):
                    # A truth test only observes the row length.
                    continue
                elif (isinstance(parent, ast.Subscript) and parent.value is node
                        and isinstance(parent.ctx, ast.Load) and scalar(context, parent.slice)):
                    continue
                elif(isinstance(parent,ast.Subscript)and parent.value is node
                     and isinstance(parent.ctx,ast.Store)and scalar(context,parent.slice)):
                    statement=parents.get(id(parent))
                    if(not isinstance(statement,(ast.Assign,ast.AugAssign))
                       or isinstance(statement,ast.Assign)and statement.targets!=[parent]
                       or not scalar(context,statement.value)):
                        valid=False
                        break
                    mutations.add(id(statement))
                    if context[0] is not None:remote_writes.append(node)
                elif isinstance(parent, ast.Attribute) and parent.value is node and parent.attr == 'append':
                    call = parents.get(id(parent))
                    if (not isinstance(call, ast.Call) or call.func is not parent
                            or len(call.args) != 1 or call.keywords or not item_value(context, call.args[0])):
                        valid = False
                        break
                    mutations.add(id(call))
                    if context[0] is not None:remote_writes.append(node)
                else:
                    valid = False
                    break
            if not valid:
                break
        def changes_owner(node):
            return (isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del))
                and unit.name_for(node) == binding_name)
        # A writing view borrows the rows mutably for the whole walk, so its
        # body must not read the owner at all.
        writers = [loop for loop in walks if unit.ordinal(loop) in stores]
        if any(inside(loop, node) for loop in writers for _, node in uses.get(root, ())):
            continue
        # No loop over a row may contain a call that lends a row mutably.
        if any(inside(loop, call) for loop in iterations if loop not in walks for call in lends):
            continue
        if remote and (remote_writes or stores or lends or writable
                       or not all(plain_calls(loop) for loop in iterations)):
            continue
        if valid and all(not any(id(node) in mutations or changes_owner(node)
                for statement in loop.body for node in ast.walk(statement)) for loop in iterations):
            proved.add(root)
            proved.update(children)
            views.update(unit.ordinal(loop) for loop in walks)
            mutable.update(stores)
    solver.row_views = frozenset(views)
    solver.mutable_row_views = frozenset(mutable)
    return frozenset(proved)
