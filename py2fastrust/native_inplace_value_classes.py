"""In-place source operators on closed Copy-field value classes.

``x op= y`` on an instance calls ``x.__iop__(y)``, which mutates the object and
returns it, and then rebinds the target. A value layout runs the same method on
a copy of the target and stores the returned copy back, which is exact when no
other live reference can observe the mutated object. This certificate proves
that for every in-place site, with these rules:

* An in-place method writes only receiver fields, returns the receiver on
  every path, reads no other parameter after its first receiver write (so an
  operand aliasing the receiver is read before it changes), and is invoked
  only by augmented assignment to an exact instance target.
* A local target is unique: it holds a fresh instance that was only lent to
  non-retaining parameters since construction.
* A list-element target belongs to an owning list variable: every value the
  variable can hold is a list whose element objects are referenced only by
  that list. Owning lists are built from fresh values, receive only fresh
  values, are never copied while their old object can still be observed, and
  flow only into owning variables.
* An element read from an owning list is a loan: it is used only by a
  non-retaining parameter or by a local that is itself used that way, and no
  element-mutating code can run while the loan is alive.

Objects outside owning lists and unique locals are never mutated, so copying
them is unobservable. Anything outside these rules keeps reference identity.
"""
import ast
from collections import defaultdict

INPLACE = {'__iadd__': ast.Add, '__isub__': ast.Sub, '__imul__': ast.Mult, '__imatmul__': ast.MatMult,
           '__itruediv__': ast.Div, '__ifloordiv__': ast.FloorDiv, '__imod__': ast.Mod, '__ipow__': ast.Pow,
           '__ilshift__': ast.LShift, '__irshift__': ast.RShift, '__iand__': ast.BitAnd, '__ixor__': ast.BitXor,
           '__ior__': ast.BitOr}
REFLECTED = {'__radd__', '__rsub__', '__rmul__', '__rmatmul__', '__rtruediv__', '__rfloordiv__', '__rmod__',
             '__rdivmod__', '__rpow__', '__rlshift__', '__rrshift__', '__rand__', '__rxor__', '__ror__'}
COMPARE = {'__eq__', '__ne__', '__lt__', '__le__', '__gt__', '__ge__'}
ANY = object()


def _unproved(reason):
    from .native_value_classes import Unproved
    return Unproved(reason)


class Certificate:
    def __init__(self, registry, owner):
        self.r = registry
        self.m = registry.model
        self.owner = owner
        self.plans = registry.plans
        self.into = defaultdict(list)
        for (scope, node_id), targets in self.m.call_edges_by_site.items():
            node = registry.nodes.get(node_id)
            for target in targets:
                self.into[target].append((scope, node))
        self.edges = self.m.call_edges_by_site

    # Small queries -----------------------------------------------------
    def kind(self, plan, node):
        return self.r.kind(plan, node)

    def holds(self, plan, node):
        return self.r.contains(self.kind(plan, node), self.owner)

    def instance(self, kind):
        """The kind is this class's instance, possibly in a union or optional, but not inside a container."""
        from .native_classes import InstanceType
        from .native_types import MaybeType, NullableType, UnionType
        if isinstance(kind, InstanceType):
            return kind.name == self.m.class_key(self.owner)
        if isinstance(kind, (MaybeType, NullableType)):
            return self.instance(kind.value)
        if isinstance(kind, UnionType):
            return any(self.instance(item) for item in kind.alternatives)
        return False

    def is_list_of_owner(self, kind):
        from .native_types import ListType
        return isinstance(kind, ListType) and self.r.contains(kind.element, self.owner)

    def name(self, plan, node):
        return self.m.resolved_name(plan, node)

    def parent(self, node):
        return self.r.parents.get(id(node))

    def targets(self, plan, node):
        return [self.plans[index] for index in self.edges.get((plan.index, id(node)), ()) if index in self.plans]

    def plain_local(self, plan, node):
        """A Name of a frame-local variable that no nested scope shares."""
        if not isinstance(node, ast.Name) or self.m.is_module_plan(plan):
            return False
        if self.m.namespace.owns(plan, node) or self.m.lexical.field_for(node) is not None:
            return False
        name = self.name(plan, node)
        if name not in plan.locals:
            return False
        binding = self.r.bindings.get(self.m.unit.ordinal(node)) if self.m.unit is not None else None
        return binding is None or binding.scope == binding.owner

    def statement(self, node):
        while node is not None and not isinstance(node, ast.stmt):
            node = self.parent(node)
        return node

    def nodes(self, plan):
        return list(self.r.own_nodes(plan))

    def suspends(self, plan):
        return (isinstance(plan.node, ast.AsyncFunctionDef) or getattr(plan, 'source_generator', None) is not None
                or getattr(plan, '_native_retained_expression', False)
                or any(isinstance(node, (ast.Yield, ast.YieldFrom, ast.Await)) for node in self.nodes(plan)))

    # Parameter binding ---------------------------------------------------
    def parameter(self, site, operand, target, receiver_bound=None):
        """The target parameter that receives ``operand`` at ``site``; ANY or None when unknown."""
        params = list(getattr(target, 'runtime_parameters', ()))
        node = target.node
        arguments = getattr(node, 'args', None)
        if arguments is not None and (arguments.vararg or arguments.kwarg or arguments.kwonlyargs):
            return None
        method = getattr(node, 'name', '')
        if isinstance(site, ast.BinOp):
            order = [site.left, site.right]
            if method in REFLECTED:
                order.reverse()
        elif isinstance(site, ast.UnaryOp):
            order = [site.operand]
        elif isinstance(site, ast.AugAssign):
            order = [site.target, site.value]
        elif isinstance(site, ast.Compare):
            return ANY if len(site.ops) == 1 and method in COMPARE else None
        elif isinstance(site, ast.Call):
            if site.keywords or any(isinstance(value, ast.Starred) for value in site.args):
                return None
            shift = 0
            if isinstance(site.func, ast.Attribute):
                if operand is site.func.value:
                    return params[0] if params and target.owner is not None else None
                if target.owner is not None:
                    shift = 1
            elif method == '__init__' and target.owner is not None:
                shift = 1
            order = [None] * shift + list(site.args)
        else:
            return None
        for index, value in enumerate(order):
            if value is operand:
                return params[index] if index < len(params) else None
        return None

    # Non-retaining parameters (greatest fixpoint) ----------------------------
    def lend(self, plan, node, retained):
        """Whether this load of an instance only lends it for the duration of one use."""
        parent = self.parent(node)
        if isinstance(parent, ast.Attribute) and parent.value is node and isinstance(parent.ctx, ast.Load):
            grand = self.parent(parent)
            if isinstance(grand, ast.Call) and grand.func is parent:
                targets = self.targets(plan, grand)
                return bool(targets) and all(target.owner is not None and self.parameter(grand, node, target) is not None
                                             and (target.index, self.parameter(grand, node, target)) not in retained
                                             for target in targets)
            return self.m.resolved_name(plan, parent) in self.owner.fields
        if isinstance(parent, ast.Call) and node in parent.args:
            if 'isinstance' in self.r.builtin(plan, parent) and parent.args[0] is node:
                return True
            return self.lent_to(plan, parent, node, retained, False)
        if isinstance(parent, (ast.BinOp, ast.UnaryOp)):
            return self.lent_to(plan, parent, node, retained, True)
        if isinstance(parent, ast.Compare):
            return self.lent_to(plan, parent, node, retained, True)
        if isinstance(parent, ast.AugAssign) and parent.value is node:
            target = self.kind(plan, parent.target)
            if target is None and isinstance(parent.target, ast.Attribute):
                field = self.owner.fields.get(self.m.resolved_name(plan, parent.target))
                target = None if field is None else self.shape(field.cell)
            numeric = target in {'int', 'bool', 'int_bool', 'float', 'complex'}
            return self.lent_to(plan, parent, node, retained, numeric)
        return False

    def lent_to(self, plan, site, operand, retained, builtin_ok):
        targets = self.targets(plan, site)
        if not targets:
            return builtin_ok
        for target in targets:
            parameter = self.parameter(site, operand, target)
            if parameter is None:
                return False
            names = [name for name in target.runtime_parameters] if parameter is ANY else [parameter]
            if any((target.index, name) in retained for name in names):
                return False
        return True

    def retaining(self):
        retained = set()
        candidates = [(plan, name) for plan in self.plans.values() for name in getattr(plan, 'runtime_parameters', ())
                      if name in plan.arguments and self.instance(self.shape(plan.arguments[name]))]
        changed = True
        while changed:
            changed = False
            for plan, name in candidates:
                if (plan.index, name) in retained:
                    continue
                if not self.parameter_lends(plan, name, retained):
                    retained.add((plan.index, name))
                    changed = True
        return retained

    def shape(self, cell):
        from .native_classes import shape
        return shape(cell)

    def parameter_lends(self, plan, name, retained):
        inplace = plan.index in self.inplace_plans
        for node in self.nodes(plan):
            if not isinstance(node, ast.Name) or self.name(plan, node) != name:
                continue
            if not self.plain_local(plan, node):
                return False
            if isinstance(node.ctx, ast.Load):
                parent = self.parent(node)
                if inplace and isinstance(parent, ast.Return) and name == plan.runtime_parameters[0]:
                    continue
                if not self.lend(plan, node, retained):
                    return False
        return True

    # Fresh values ----------------------------------------------------------
    def fresh(self, plan, node, unique=frozenset()):
        if node is None:
            return False
        if self.r.constructor(plan, node, self.owner):
            return True
        if isinstance(node, ast.Name):
            return self.name(plan, node) in unique and self.plain_local(plan, node)
        if isinstance(node, (ast.Call, ast.BinOp, ast.UnaryOp)) and self.r.direct(plan, node, self.owner):
            targets = self.targets(plan, node)
            return bool(targets) and all(target.index in self.fresh_results for target in targets)
        return False

    def fresh_results_fixpoint(self):
        self.fresh_results = {plan.index for plan in self.plans.values()
                              if getattr(plan, 'result', None) is not None and self.r.contains(self.shape(plan.result), self.owner)
                              and isinstance(plan.node, (ast.FunctionDef, ast.Lambda)) and not self.suspends(plan)}
        changed = True
        while changed:
            changed = False
            for index in sorted(self.fresh_results):
                plan = self.plans[index]
                flow = UniqueFlow(self, plan, track_returns=True)
                if not flow.run() or not flow.returns_fresh:
                    self.fresh_results.discard(index)
                    changed = True

    # Main proof ---------------------------------------------------------------
    def inplace_methods(self):
        """(method name, plan) for every reached specialization that writes receiver fields."""
        definitions = {id(plan.node): method for method, plan in self.owner.methods.items() if method != '__init__'}
        found = []
        for plan in self.plans.values():
            method = definitions.get(id(plan.node))
            params = getattr(plan, 'runtime_parameters', ())
            if method is None or not params:
                continue
            for node in self.nodes(plan):
                if (isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
                        and isinstance(node.value, ast.Name) and self.name(plan, node.value) == params[0]):
                    if method not in INPLACE:
                        raise _unproved('a method other than an in-place operator writes receiver fields')
                    found.append((method, plan))
                    break
        return found

    def certify(self):
        methods = self.inplace_methods()
        if not methods:
            return frozenset()
        self.inplace_names = {method for method, _ in methods}
        self.inplace_plans = {plan.index for _, plan in methods}
        for method, plan in methods:
            self.shape_check(method, plan)
        self.retained = self.retaining()
        for method, plan in methods:
            for name in plan.runtime_parameters[1:]:
                if (plan.index, name) in self.retained:
                    raise _unproved('an in-place operator retains its operand')
        self.fresh_results_fixpoint()
        sites = {}
        for method, plan in methods:
            for scope, node in self.into[plan.index]:
                caller = self.plans.get(scope)
                if (caller is None or not isinstance(node, ast.AugAssign) or not isinstance(node.op, INPLACE[method])
                        or not set(self.edges.get((scope, id(node)), ())) <= self.inplace_plans
                        or not self.r.direct(caller, node.target, self.owner)):
                    raise _unproved('an in-place operator is invoked outside exact augmented assignment')
                sites[(scope, id(node))] = (caller, node)
        sites = list(sites.values())
        harmful = [(plan, node) for plan, node in sites if isinstance(node.target, ast.Subscript)]
        for plan, node in sites:
            if not isinstance(node.target, (ast.Name, ast.Subscript)):
                raise _unproved('an in-place operator mutates an instance held by an attribute')
        # Plans that can execute an element mutation, directly or through calls.
        callers = defaultdict(set)
        for (scope, _), targets in self.edges.items():
            for target in targets:
                callers[target].add(scope)
        self.mutating = set()
        stack = [plan.index for plan, _ in harmful]
        while stack:
            index = stack.pop()
            if index in self.mutating:
                continue
            self.mutating.add(index)
            stack.extend(callers[index])
        # Local targets must be unique where they are mutated.
        for plan in {plan.index: plan for plan, node in sites if isinstance(node.target, ast.Name)}.values():
            flow = UniqueFlow(self, plan)
            if not flow.run() or flow.failed_sites:
                raise _unproved('an in-place operator can mutate a published local instance')
        # Element targets must belong to owning list variables.
        self.owning_fixpoint(harmful)
        for plan, node in harmful:
            container = node.target.value
            if not isinstance(container, ast.Name) or (plan.index, self.name(plan, container)) not in self.owning:
                raise _unproved('an in-place operator mutates an element of a list that is not proved owning')
        return frozenset(self.inplace_plans)

    def shape_check(self, method, plan):
        node = plan.node
        if not isinstance(node, ast.FunctionDef) or node.decorator_list or self.suspends(plan):
            raise _unproved('an in-place operator is not a plain synchronous method')
        receiver = plan.runtime_parameters[0]
        others = set(plan.runtime_parameters[1:])
        for child in ast.walk(node):
            if child is node:
                continue
            if isinstance(child, (ast.For, ast.While, ast.Try, ast.TryStar, ast.With, ast.Match, ast.Lambda,
                                  ast.FunctionDef, ast.ClassDef, ast.GeneratorExp, ast.ListComp, ast.SetComp,
                                  ast.DictComp, ast.NamedExpr, ast.Global, ast.Nonlocal, ast.Delete)):
                raise _unproved('an in-place operator has control flow or scopes outside the proved shape')
            if isinstance(child, ast.Return) and not (isinstance(child.value, ast.Name) and self.name(plan, child.value) == receiver):
                raise _unproved('an in-place operator does not return its receiver')
            if isinstance(child, ast.Name) and self.name(plan, child) == receiver:
                parent = self.parent(child)
                if not (isinstance(parent, ast.Return) or isinstance(parent, ast.Attribute) and parent.value is child
                        and self.m.resolved_name(plan, parent) in self.owner.fields
                        and not isinstance(self.parent(parent), ast.Call)):
                    raise _unproved('an in-place operator uses its receiver other than for fields')
        if not node.body or not isinstance(node.body[-1], ast.Return):
            raise _unproved('an in-place operator does not return its receiver on every path')

        def walk(body, written):
            for statement in body:
                if isinstance(statement, ast.If):
                    if written and self.reads(plan, statement.test, others):
                        raise _unproved('an in-place operator reads an operand after writing its receiver')
                    if written and not self.cannot_raise(plan, statement.test, receiver):
                        raise _unproved('an in-place operator can raise after writing its receiver')
                    written = walk(statement.body, written) | walk(statement.orelse, written)
                    continue
                if written and self.reads(plan, statement, others):
                    raise _unproved('an in-place operator reads an operand after writing its receiver')
                # A partially updated receiver must not be observable through
                # an exception: the copy is stored back only on return.
                if written and not self.cannot_raise(plan, statement, receiver):
                    raise _unproved('an in-place operator can raise after writing its receiver')
                if (isinstance(statement, ast.Assign) and any(isinstance(target, (ast.Tuple, ast.List)) for target in statement.targets)
                        and any(isinstance(child, ast.Attribute) and isinstance(child.ctx, ast.Store) for child in ast.walk(statement))):
                    raise _unproved('an in-place operator unpacks into receiver fields')
                if any(isinstance(child, ast.Attribute) and isinstance(child.ctx, ast.Store) for child in ast.walk(statement)):
                    written = True
            return written
        walk(node.body, False)

    def cannot_raise(self, plan, node, receiver):
        """Only receiver scalar fields, constants and non-raising arithmetic or comparisons."""
        safe_kinds = {'int', 'bool', 'int_bool', 'float'}
        for child in ast.walk(node):
            if isinstance(child, (ast.Return, ast.Assign, ast.AugAssign, ast.Expr, ast.Compare, ast.BoolOp,
                                  ast.Constant, ast.Load, ast.Store, ast.operator, ast.cmpop, ast.boolop,
                                  ast.unaryop, ast.UnaryOp, ast.Pass)):
                if isinstance(child, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in child.ops):
                    return False
                if isinstance(child, ast.operator) and not isinstance(child, (ast.Add, ast.Sub, ast.Mult, ast.BitAnd, ast.BitOr, ast.BitXor)):
                    return False
                continue
            if isinstance(child, ast.BinOp):
                if not all(self.field_kind(plan, side) in safe_kinds or isinstance(side, (ast.Constant, ast.BinOp, ast.UnaryOp))
                           for side in (child.left, child.right)):
                    return False
                continue
            if isinstance(child, ast.Name) and self.name(plan, child) == receiver:
                continue
            if isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name) and self.name(plan, child.value) == receiver:
                if self.field_kind(plan, child) not in safe_kinds:
                    return False
                continue
            return False
        return True

    def field_kind(self, plan, node):
        if isinstance(node, ast.Attribute):
            field = self.owner.fields.get(self.m.resolved_name(plan, node))
            return None if field is None else self.shape(field.cell)
        if isinstance(node, ast.Constant):
            return 'int' if type(node.value) is int else None
        return self.kind(plan, node)

    def reads(self, plan, node, names):
        return any(isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load) and self.name(plan, child) in names
                   for child in ast.walk(node))

    # Owning lists (greatest fixpoint) ----------------------------------------
    def owning_fixpoint(self, harmful):
        candidates = set()
        for plan in self.plans.values():
            if self.m.is_module_plan(plan) or self.suspends(plan):
                continue
            for name in plan.locals:
                cell = plan.arguments.get(name) if name in getattr(plan, 'runtime_parameters', ()) else None
                kind = self.shape(cell) if cell is not None else self.m.namespace.local_kind(plan, name)
                if self.is_list_of_owner(kind):
                    candidates.add((plan.index, name))
        self.owning = set(candidates)
        changed = True
        while changed:
            changed = False
            for key in sorted(self.owning):
                plan = self.plans[key[0]]
                if not self.owning_variable(plan, key[1]):
                    self.owning.discard(key)
                    changed = True

    def owning_value(self, plan, node):
        """A freshly built list whose element objects nothing else references."""
        if isinstance(node, ast.List):
            return all(self.fresh(plan, value) for value in node.elts)
        if isinstance(node, ast.ListComp):
            return self.fresh(plan, node.elt)
        if isinstance(node, ast.Call) and 'list' in self.r.builtin(plan, node) and len(node.args) == 1 and not node.keywords:
            inner = node.args[0]
            if isinstance(inner, ast.Call) and 'map' in self.r.builtin(plan, inner) and len(inner.args) == 2:
                from .native_module_linking import ClassReferenceType
                callee = self.kind(plan, inner.args[0])
                return isinstance(callee, ClassReferenceType) and callee.definition == self.owner.index
        return False

    def owning_variable(self, plan, name):
        params = getattr(plan, 'runtime_parameters', ())
        copies = False
        for node in self.nodes(plan):
            if not isinstance(node, ast.Name) or self.name(plan, node) != name:
                continue
            if not self.plain_local(plan, node):
                return False
            parent = self.parent(node)
            if isinstance(node.ctx, ast.Store):
                if isinstance(parent, ast.Assign) and len(parent.targets) == 1 and parent.targets[0] is node:
                    value = parent.value
                    if self.owning_value(plan, value):
                        continue
                    if (isinstance(value, ast.Subscript) and isinstance(value.slice, ast.Slice)
                            and isinstance(value.value, ast.Name) and self.name(plan, value.value) == name):
                        copies = True
                        continue
                    return False
                if isinstance(parent, ast.Tuple) and self.swap(plan, parent):
                    continue
                return False
            if isinstance(node.ctx, ast.Del):
                return False
            if not self.owning_use(plan, node, name):
                return False
        # A swap moves another parameter's list into this variable; a copy
        # made here then shares that caller list's element objects too.
        sources = {name} | (self.swap_partners(plan, name) if copies else set())
        for source in sources & set(params):
            for scope, site in self.into[plan.index]:
                caller = self.plans.get(scope)
                if caller is None or not isinstance(site, ast.Call):
                    return False
                argument = self.argument_for(site, plan, source)
                if argument is None:
                    return False
                if self.owning_value(caller, argument):
                    continue
                if not (isinstance(argument, ast.Name) and (caller.index, self.name(caller, argument)) in self.owning):
                    return False
                if copies and not self.dead_after(caller, site, argument):
                    return False
        return True

    def swap_partners(self, plan, name):
        """Every list variable that can reach ``name`` through tuple swaps in this frame."""
        groups = []
        for node in self.nodes(plan):
            if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Tuple)
                    and isinstance(node.value, ast.Tuple)):
                names = {self.name(plan, item) for item in [*node.targets[0].elts, *node.value.elts]
                         if isinstance(item, ast.Name) and self.is_list_of_owner(self.kind(plan, item))}
                groups.append(names)
        reached, changed = {name}, True
        while changed:
            changed = False
            for group in groups:
                if group & reached and not group <= reached:
                    reached |= group
                    changed = True
        return reached - {name}

    def argument_for(self, site, plan, name):
        if site.keywords or any(isinstance(value, ast.Starred) for value in site.args):
            return None
        params = list(plan.runtime_parameters)
        shift = 1 if isinstance(site.func, ast.Attribute) and plan.owner is not None else 0
        index = params.index(name) - shift
        return site.args[index] if 0 <= index < len(site.args) else None

    def swap(self, plan, target):
        parent = self.parent(target)
        if not (isinstance(parent, ast.Assign) and len(parent.targets) == 1 and parent.targets[0] is target
                and isinstance(parent.value, ast.Tuple) and len(parent.value.elts) == len(target.elts)):
            return False
        names = []
        for side in (target.elts, parent.value.elts):
            for item in side:
                if isinstance(item, ast.Name) and self.is_list_of_owner(self.kind(plan, item)):
                    names.append(self.name(plan, item))
        lists = [item for item in target.elts if self.is_list_of_owner(self.kind(plan, item))]
        sources = [item for item in parent.value.elts if self.is_list_of_owner(self.kind(plan, item))]
        return (len(lists) == len(sources) and all(isinstance(item, ast.Name) for item in lists + sources)
                and {self.name(plan, item) for item in lists} == {self.name(plan, item) for item in sources}
                and all((plan.index, value) in self.owning for value in names))

    def owning_use(self, plan, node, name):
        parent = self.parent(node)
        if isinstance(parent, ast.Subscript) and parent.value is node:
            if isinstance(parent.slice, ast.Slice):
                grand = self.parent(parent)
                return (isinstance(grand, ast.Assign) and grand.value is parent and len(grand.targets) == 1
                        and isinstance(grand.targets[0], ast.Name) and self.name(plan, grand.targets[0]) == name)
            if isinstance(parent.ctx, ast.Store):
                grand = self.parent(parent)
                if isinstance(grand, ast.AugAssign) and grand.target is parent:
                    return True
                return isinstance(grand, ast.Assign) and len(grand.targets) == 1 and self.fresh(plan, grand.value)
            if isinstance(parent.ctx, ast.Load):
                grand = self.parent(parent)
                if isinstance(grand, ast.AugAssign) and grand.target is parent:
                    return True
                return self.loan(plan, parent)
            return False
        if isinstance(parent, ast.Call) and node in parent.args and len(parent.args) == 1 and 'len' in self.r.builtin(plan, parent):
            return True
        if (isinstance(parent, ast.Attribute) and parent.value is node and parent.attr == 'append'
                and isinstance(self.parent(parent), ast.Call) and self.parent(parent).func is parent):
            call = self.parent(parent)
            return len(call.args) == 1 and not call.keywords and self.fresh(plan, call.args[0])
        if isinstance(parent, ast.Return) or isinstance(parent, ast.Tuple) and isinstance(self.parent(parent), ast.Return):
            return True  # The frame ends; the caller receives the only reference.
        if isinstance(parent, ast.Tuple):
            grand = self.parent(parent)
            return (isinstance(grand, ast.Assign) and grand.value is parent and len(grand.targets) == 1
                    and isinstance(grand.targets[0], ast.Tuple) and self.swap(plan, grand.targets[0]))
        if isinstance(parent, ast.Call) and node in parent.args:
            targets = self.targets(plan, parent)
            if not targets:
                return False
            for target in targets:
                parameter = self.parameter(parent, node, target)
                if parameter is None or parameter is ANY or (target.index, parameter) not in self.owning:
                    return False
            return True
        if isinstance(parent, ast.For) and parent.iter is node:
            return self.loan_target(plan, parent.target)
        return False

    def dead_after(self, plan, site, argument):
        statement = self.statement(site)
        node = statement
        while node is not None and node is not plan.node:
            if isinstance(node, (ast.For, ast.While, ast.AsyncFor)):
                return False
            node = self.parent(node)
        name = self.name(plan, argument)
        end = (statement.end_lineno, statement.end_col_offset)
        for node in self.nodes(plan):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node is not argument and self.name(plan, node) == name:
                if (node.lineno, node.col_offset) >= (statement.lineno, statement.col_offset):
                    return False
        return True

    # Loans from owning lists --------------------------------------------------
    def loan(self, plan, element):
        """An element read from an owning list: used once by a non-retaining parameter, or by a loan local."""
        parent = self.parent(element)
        if isinstance(parent, ast.Assign) and parent.value is element and len(parent.targets) == 1:
            return self.loan_target(plan, parent.targets[0])
        if not self.lend(plan, element, self.retained):
            return False
        statement = self.statement(element)
        # No element mutation may run while the copy stands in for the object,
        # except the in-place operator whose operand it is (read before writing).
        for node in ast.walk(statement):
            if isinstance(node, (ast.Call, ast.BinOp, ast.UnaryOp, ast.Compare, ast.AugAssign)):
                for target in self.targets(plan, node):
                    if target.index in self.mutating:
                        return False
        return True

    def loan_target(self, plan, target):
        if not isinstance(target, ast.Name) or not self.plain_local(plan, target):
            return False
        if plan.index in self.mutating or self.suspends(plan):
            return False
        name = self.name(plan, target)
        for node in self.nodes(plan):
            if isinstance(node, ast.Name) and self.name(plan, node) == name:
                if not self.plain_local(plan, node):
                    return False
                parent = self.parent(node)
                if isinstance(parent, ast.AugAssign) and parent.target is node:
                    return False
                if isinstance(node.ctx, ast.Load) and not self.lend(plan, node, self.retained):
                    return False
        return True


class UniqueFlow:
    """Forward proof that local instances are fresh and only lent since construction."""

    def __init__(self, certificate, plan, track_returns=False):
        self.c = certificate
        self.plan = plan
        self.track_returns = track_returns
        self.returns_fresh = True
        self.failed_sites = []
        self.unsupported = False

    def run(self):
        body = self.plan.node.body
        if not isinstance(body, list):
            if self.track_returns and self.c.r.contains(self.c.kind(self.plan, body), self.c.owner):
                self.returns_fresh = self.c.fresh(self.plan, body)
            return True
        self.block(body, frozenset())
        return not self.unsupported

    def local(self, node):
        return isinstance(node, ast.Name) and self.c.r.local(self.plan, node, self.c.owner) and self.c.plain_local(self.plan, node)

    def loads(self, node, state):
        """Remove locals published by any non-lending load inside ``node``."""
        if node is None:
            return state
        for child in ast.walk(node):
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load) and self.c.name(self.plan, child) in state:
                parent = self.c.parent(child)
                if isinstance(parent, ast.AugAssign) and parent.target is child:
                    continue
                if (isinstance(parent, ast.Attribute) and parent.value is child and isinstance(parent.ctx, ast.Store)
                        and self.c.m.resolved_name(self.plan, parent) in self.c.owner.fields):
                    continue  # A field write on a unique local keeps it unpublished.
                if not self.c.lend(self.plan, child, self.c.retained if hasattr(self.c, 'retained') else set()):
                    state = state - {self.c.name(self.plan, child)}
        return state

    def assign(self, target, value, state):
        if isinstance(target, ast.Name):
            name = self.c.name(self.plan, target)
            if self.local(target) and value is not None and self.c.fresh(self.plan, value):
                return state | {name}
            return state - {name}
        if isinstance(target, (ast.Tuple, ast.List)):
            for item in target.elts:
                state = self.assign(item, None, state)
        return state

    def block(self, body, state):
        breaks, continues = [], []
        for statement in body:
            if state is None:
                break
            if isinstance(statement, ast.Assign):
                state = self.loads(statement.value, state)
                for target in statement.targets:
                    if not isinstance(target, ast.Name):
                        state = self.loads(target, state)
                    state = self.assign(target, statement.value if len(statement.targets) == 1 else None, state)
            elif isinstance(statement, ast.AnnAssign):
                state = self.loads(statement.value, state)
                state = self.assign(statement.target, statement.value, state)
            elif isinstance(statement, ast.AugAssign):
                target = statement.target
                inplace = (isinstance(target, ast.Name) and self.c.r.direct(self.plan, target, self.c.owner)
                           and any(index in self.c.inplace_plans
                                   for index in self.c.edges.get((self.plan.index, id(statement)), ())))
                if inplace and self.c.name(self.plan, target) not in state:
                    self.failed_sites.append(statement)
                state = self.loads(statement.value, state)
                if not isinstance(target, ast.Name):
                    state = self.loads(target, state)
                elif not inplace:
                    state = state - {self.c.name(self.plan, target)}
            elif isinstance(statement, ast.If):
                state = self.loads(statement.test, state)
                yes, yes_breaks, yes_continues = self.block(statement.body, state)
                no, no_breaks, no_continues = self.block(statement.orelse, state)
                breaks += yes_breaks + no_breaks
                continues += yes_continues + no_continues
                state = self.join([yes, no])
            elif isinstance(statement, (ast.For, ast.While)):
                if isinstance(statement, ast.For):
                    state = self.loads(statement.iter, state)
                header = state
                while True:
                    start = header
                    if isinstance(statement, ast.For):
                        start = self.assign(statement.target, None, start)
                    else:
                        start = self.loads(statement.test, start)
                    inside, inner_breaks, inner_continues = self.block(statement.body, start)
                    following = self.join([state, inside, *inner_continues])
                    if following == header:
                        break
                    header = following
                otherwise, other_breaks, other_continues = self.block(statement.orelse, header)
                breaks += other_breaks
                continues += other_continues
                state = self.join([otherwise, *inner_breaks])
            elif isinstance(statement, ast.Break):
                breaks.append(state)
                state = None
            elif isinstance(statement, ast.Continue):
                continues.append(state)
                state = None
            elif isinstance(statement, ast.Return):
                value = statement.value
                if self.track_returns and value is not None and self.c.r.contains(self.c.kind(self.plan, value), self.c.owner):
                    if not self.c.fresh(self.plan, value, state):
                        self.returns_fresh = False
                self.loads(value, state)
                state = None
            elif isinstance(statement, ast.Raise):
                state = None
            elif isinstance(statement, (ast.With, ast.Try, ast.TryStar, ast.Match, ast.AsyncWith, ast.AsyncFor)):
                # Cleanup and handlers can re-enter source code; start nested
                # blocks from no unique local and forget them afterwards.
                for child in ast.iter_child_nodes(statement):
                    if isinstance(child, ast.expr):
                        self.loads(child, frozenset())
                for field in ('body', 'orelse', 'finalbody'):
                    nested = getattr(statement, field, None)
                    if nested:
                        _, inner_breaks, inner_continues = self.block(nested, frozenset())
                        breaks += [frozenset() for _ in inner_breaks]
                        continues += [frozenset() for _ in inner_continues]
                for handler in getattr(statement, 'handlers', ()):
                    self.block(handler.body, frozenset())
                for case in getattr(statement, 'cases', ()):
                    self.block(case.body, frozenset())
                state = frozenset()
            elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                state = self.loads(statement, state)
            else:
                state = self.loads(statement, state)
        return state, breaks, continues

    @staticmethod
    def join(states):
        states = [state for state in states if state is not None]
        if not states:
            return None
        result = states[0]
        for state in states[1:]:
            result = result & state
        return result


def certify(registry, owner):
    return Certificate(registry, owner).certify()
