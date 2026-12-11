"""Instance list-of-list fields whose rows live inline in one shared outer list.

A family is a set of instance fields and function locals of one nested list
type that are only connected to each other by plain assignments. When every
use of every member is one of

* a fresh nested allocation bound to members (``self.t = t = [[...] ...]``),
* a whole-list copy between members (``t = self.t``, parallel assignments),
* an item read, item store or row store through a full index chain,
* ``len(row)``, ``row.append(x)`` on a row of leaves, or iteration over a
  row of leaves in a loop that cannot change that family,

then no row is ever observable as an object, so rows need no identity of
their own. The outer list keeps reference semantics (``Rc<RefCell<..>>`` is
shared by all members), while rows are plain nested ``Vec`` values. Leaves
keep their ordinary carrier. Rows are always fresh when created, so the
conversion from the ordinary carrier moves each row out of its unique handle.

A leaf that is a union of one list type and scalars is stored inline as well
(``ClassRowLeafN``) when the leaf itself is never observed as an object: it is
only indexed, measured with ``len`` or replaced by a scalar or a fresh list.
"""
import ast
from dataclasses import dataclass, field

from .native_types import ListType


@dataclass
class Family:
    number: int
    kind: object
    depth: int
    leaf: object
    inline: bool = False
    fields: set = field(default_factory=set)
    locals: set = field(default_factory=set)


class Unproved(Exception):
    pass


def layout(kind):
    """(depth, leaf) for a list of lists, else None."""
    depth = 0
    while type(kind) is ListType:
        depth += 1
        kind = kind.element
    return (depth, kind) if depth >= 2 else None


class Registry:
    def __init__(self, model):
        self.model = model
        self.families = {}          # key -> Family
        self.fields = {}            # (owner index, field index) -> Family
        self.locals = {}            # (plan index, name) -> Family
        self.roots = {}             # id(root Name) -> Family (chains, len, append, snapshots)
        self.snapshots = set()      # id(row chain end) iterated by value
        self.appends = set()        # id(append Call)
        self.assignments = {}       # id(Assign) -> Family
        self.reasons = {}
        if model.unit is None or getattr(model, 'gc_classes', ()):
            return
        reflective = {'getattr', 'setattr', 'delattr', 'vars', 'locals', 'globals', 'eval', 'exec'}
        if any(isinstance(node, ast.Name) and node.id in reflective
               or isinstance(node, ast.Attribute) and node.attr == '__dict__'
               for node in ast.walk(model.unit.tree)):
            return
        self.values = model.value_classes
        self.parents = self.values.parents
        self.plans = [plan for plan in model.plans if plan.reachable]
        self.parent = {}
        self.members = {}           # key -> set of keys (adjacency)
        self.invalid = {}
        self.kinds = {}
        self.uses = []              # (key, kind of use, node, plan)
        self.loops = []             # (key, loop node, plan)
        self.mutations = []         # (key, plan, node) family mutations
        self.created = set()
        self.leaf_escapes = set()   # keys whose union leaves are observed whole
        self.producers = []         # (key, plan, value node, depth) filling leaves
        for plan in self.plans:
            self.scan(plan)
        self.solve()

    # ----- keys -----------------------------------------------------------
    def kind(self, plan, node):
        try:
            return self.values.kind(plan, node)
        except Exception:
            return None

    def owner_of(self, kind):
        from .native_classes import InstanceType
        if not isinstance(kind, InstanceType):
            return None
        return self.model.classes.get(kind.name)

    def key(self, plan, node):
        """Family key of a Name or instance field Attribute, else None."""
        model = self.model
        if isinstance(node, ast.Name):
            name = model.resolved_name(plan, node)
            return ('local', plan.index, name)
        if isinstance(node, ast.Attribute):
            owner = self.owner_of(self.kind(plan, node.value))
            name = model.resolved_name(plan, node)
            if owner is None or name not in owner.fields:
                return ('opaque', id(node))
            return ('field', owner.index, name)
        return None

    def link(self, first, second):
        self.members.setdefault(first, set()).add(second)
        self.members.setdefault(second, set()).add(first)

    def fail(self, key, reason):
        self.invalid.setdefault(key, reason)
        self.members.setdefault(key, set())

    def note(self, key, kind):
        self.members.setdefault(key, set())
        previous = self.kinds.setdefault(key, kind)
        if previous != kind:
            self.fail(key, 'members have different list types')

    # ----- scan -----------------------------------------------------------
    def candidate(self, kind):
        return kind is not None and layout(kind) is not None

    def local_ok(self, plan, node):
        model = self.model
        if model.is_module_plan(plan) or model.namespace.owns(plan, node):
            return False
        if model.lexical.field_for(node) is not None:
            return False
        return model.resolved_name(plan, node) in plan.locals

    def safe(self, plan, node):
        """No source call, binding expression or family mutation inside."""
        for child in ast.walk(node):
            if isinstance(child, (ast.NamedExpr, ast.Lambda, ast.Yield, ast.YieldFrom, ast.Await)):
                return False
            if isinstance(child, ast.Call):
                if self.model.call_edges_by_site.get((plan.index, id(child))):
                    return False
                site = self.model.callable_cells.sites.get((plan.index, id(child)))
                if site is not None and (site.targets or site.members):
                    return False
                if isinstance(child.func, ast.Attribute) and self.candidate_contains(self.kind(plan, child.func.value)):
                    return False
        return True

    def candidate_contains(self, kind):
        while type(kind) is ListType:
            if layout(kind) is not None:
                return True
            kind = kind.element
        return False

    def scan(self, plan):
        model = self.model
        for node in self.values.own_nodes(plan):
            if not isinstance(node, (ast.Name, ast.Attribute)):
                continue
            kind = self.kind(plan, node)
            if not self.candidate(kind):
                continue
            key = self.key(plan, node)
            self.note(key, kind)
            # An unusable member still links its assignment partners, so the
            # failure reaches the whole family.
            if key[0] == 'opaque':
                self.fail(key, 'not an instance field')
            if key[0] == 'local' and not self.local_ok(plan, node):
                self.fail(key, 'not a private function local')
            if isinstance(node.ctx, ast.Del):
                self.fail(key, 'deleted')
                continue
            if isinstance(node.ctx, ast.Store):
                self.store(plan, node, key)
            else:
                self.load(plan, node, key)
        for name in plan.arguments:
            key = ('local', plan.index, name)
            if key in self.members:
                self.fail(key, 'a parameter is a producer')

    def assignment_targets(self, plan, assign):
        """Family keys of every target of a plain assignment, or None."""
        keys = []
        for target in assign.targets:
            if not isinstance(target, (ast.Name, ast.Attribute)):
                return None
            if not self.candidate(self.kind(plan, target)):
                return None
            keys.append(self.key(plan, target))
        return keys

    def store(self, plan, node, key):
        parent = self.parents.get(id(node))
        if isinstance(parent, ast.Tuple) and isinstance(self.parents.get(id(parent)), ast.Assign):
            assign = self.parents[id(parent)]
            if (len(assign.targets) == 1 and assign.targets[0] is parent and isinstance(assign.value, ast.Tuple)
                    and len(assign.value.elts) == len(parent.elts) and isinstance(node, ast.Name)):
                value = assign.value.elts[parent.elts.index(node)]
                if isinstance(value, (ast.Name, ast.Attribute)) and self.candidate(self.kind(plan, value)):
                    self.link(key, self.key(plan, value))
                    self.assignments[id(assign)] = None
                    return
            self.fail(key, 'unpacked from another value')
            return
        if not isinstance(parent, ast.Assign) or node not in parent.targets:
            self.fail(key, 'bound other than by a plain assignment')
            return
        keys = self.assignment_targets(plan, parent)
        if keys is None:
            self.fail(key, 'assigned together with another target')
            return
        for other in keys:
            self.link(key, other)
        value = parent.value
        if isinstance(value, (ast.Name, ast.Attribute)) and self.candidate(self.kind(plan, value)):
            self.link(key, self.key(plan, value))
        elif self.fresh(plan, value, layout(self.kind(plan, node))[0]):
            self.created.add(key)
            self.producers.append((key, plan, value, layout(self.kind(plan, node))[0]))
        else:
            self.fail(key, 'assigned from a value that may share rows')
            return
        self.assignments[id(parent)] = None

    def whole(self, plan, node, parent):
        """A whole member value only flows into member targets (linked there)."""
        if isinstance(parent, ast.Assign) and parent.value is node:
            return self.assignment_targets(plan, parent) is not None
        assign = self.parents.get(id(parent))
        if (isinstance(parent, ast.Tuple) and isinstance(assign, ast.Assign) and assign.value is parent
                and len(assign.targets) == 1 and isinstance(assign.targets[0], ast.Tuple)
                and len(assign.targets[0].elts) == len(parent.elts)):
            target = assign.targets[0].elts[parent.elts.index(node)]
            return isinstance(target, ast.Name) and self.candidate(self.kind(plan, target))
        return False

    def fresh(self, plan, node, depth):
        """Every row level of ``node`` is a new list."""
        if depth == 0:
            return True
        if isinstance(node, ast.List):
            return all(not isinstance(child, ast.Starred) and self.fresh(plan, child, depth - 1) for child in node.elts)
        if isinstance(node, ast.ListComp):
            return ((plan.index, id(node)) in self.model.comprehensions
                    and self.fresh(plan, node.elt, depth - 1))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult) and depth == 1:
            literal = node.left if isinstance(node.left, ast.List) else node.right if isinstance(node.right, ast.List) else None
            return literal is not None and self.fresh(plan, literal, 1)
        return False

    def load(self, plan, node, key):
        model = self.model
        depth = layout(self.kind(plan, node))[0]
        parent = self.parents.get(id(node))
        if isinstance(node, ast.Attribute):
            # Whole field loads only feed member assignments.
            if not self.whole(plan, node, parent):
                self.fail(key, 'a field value is used directly')
            return
        end, levels = node, 0
        while levels < depth:
            above = self.parents.get(id(end))
            if not isinstance(above, ast.Subscript) or above.value is not end:
                break
            if isinstance(above.slice, ast.Slice) or self.kind(plan, above.slice) not in ('int', 'bool', 'int_bool'):
                self.fail(key, 'sliced or non-integer index')
                return
            if not self.safe(plan, above.slice):
                self.fail(key, 'an index can run source code')
                return
            end, levels = above, levels + 1
        consumer = self.parents.get(id(end))
        if levels == 0:
            if not self.whole(plan, node, consumer):
                self.fail(key, 'a whole list value escapes')
            return
        self.roots[id(node)] = key
        context = end.ctx
        if isinstance(context, ast.Del):
            self.fail(key, 'deletion')
            return
        if isinstance(context, ast.Store):
            if not (isinstance(consumer, ast.Assign) and consumer.targets == [end]):
                self.fail(key, 'stored other than by a plain assignment')
                return
            if levels < depth and not self.fresh(plan, consumer.value, depth - levels):
                self.fail(key, 'a stored row may be shared')
                return
            self.assignments[id(consumer)] = None
            self.producers.append((key, plan, consumer.value, depth - levels))
            # Item stores change what an iterated row copy must show as well.
            self.mutations.append((key, plan, consumer))
            return
        if levels == depth:
            # ``leaf[x] = value`` stores into the list a union leaf carries.
            assign = self.parents.get(id(consumer))
            indexed = (isinstance(consumer, ast.Subscript) and consumer.value is end
                       and not isinstance(consumer.slice, ast.Slice)
                       and self.kind(plan, consumer.slice) in ('int', 'bool', 'int_bool')
                       and self.safe(plan, consumer.slice))
            if indexed and isinstance(consumer.ctx, ast.Store):
                if isinstance(assign, ast.Assign) and assign.targets == [consumer]:
                    self.assignments[id(assign)] = None
                else:
                    self.leaf_escapes.add(key)
            elif not (indexed and isinstance(consumer.ctx, ast.Load)) and not (
                    isinstance(consumer, ast.Call) and consumer.args == [end] and not consumer.keywords
                    and 'len' in self.values.builtin(plan, consumer)):
                self.leaf_escapes.add(key)
            return
        if (isinstance(consumer, ast.Call) and consumer.args == [end] and not consumer.keywords
                and 'len' in self.values.builtin(plan, consumer)):
            return
        if isinstance(consumer, ast.Attribute) and consumer.value is end and consumer.attr == 'append':
            call = self.parents.get(id(consumer))
            if (levels == depth - 1 and isinstance(call, ast.Call) and call.func is consumer
                    and len(call.args) == 1 and not call.keywords
                    and not isinstance(call.args[0], ast.Starred) and self.safe(plan, call.args[0])
                    and not model.call_edges_by_site.get((plan.index, id(call)))):
                self.appends.add(id(call))
                self.mutations.append((key, plan, call))
                self.producers.append((key, plan, call.args[0], 0))
                return
            self.fail(key, 'a row method other than append')
            return
        if levels == depth - 1:
            loop = None
            if isinstance(consumer, ast.For) and consumer.iter is end:
                loop = consumer
            elif (isinstance(consumer, ast.Call) and consumer.args == [end] and not consumer.keywords
                  and 'enumerate' in self.values.builtin(plan, consumer)):
                above = self.parents.get(id(consumer))
                if isinstance(above, ast.For) and above.iter is consumer:
                    loop = above
            if loop is not None and not loop.orelse:
                self.snapshots.add(id(end))
                self.leaf_escapes.add(key)
                self.loops.append((key, loop, plan))
                return
        self.fail(key, 'a row value escapes')

    def leaf_value(self, plan, node, leaf, row, shared):
        """``node`` is a scalar alternative or (unless ``shared``) a fresh row."""
        kind = self.kind(plan, node)
        if kind in leaf.alternatives and kind is not row and kind != row:
            return True
        return not shared and kind == row and self.fresh(plan, node, 1)

    def inline_fresh(self, plan, node, depth, leaf, row, shared=False):
        """Like ``fresh``, and every leaf it creates can be stored inline."""
        if depth == 0:
            return self.leaf_value(plan, node, leaf, row, shared)
        if isinstance(node, ast.List):
            return all(self.inline_fresh(plan, child, depth - 1, leaf, row, shared) for child in node.elts)
        if isinstance(node, ast.ListComp):
            return self.inline_fresh(plan, node.elt, depth - 1, leaf, row, shared)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult) and depth == 1:
            literal = node.left if isinstance(node.left, ast.List) else node.right
            # Repetition shares each leaf, so only scalars may be repeated.
            return all(self.inline_fresh(plan, child, 0, leaf, row, True) for child in literal.elts)
        return False

    def inline(self, component, leaf):
        from .native_borrowed_list_rows import _row
        from .native_types import UnionType
        if type(leaf) is not UnionType or _row(leaf) is None or component & self.leaf_escapes:
            return False
        row = _row(leaf)
        return all(self.inline_fresh(plan, value, depth, leaf, row)
                   for key, plan, value, depth in self.producers if key in component)

    # ----- solve ----------------------------------------------------------
    def solve(self):
        from .native_owned_object_places import selected as owned_object
        from .native_value_classes import selected as value_selected
        from .native_copy_scalar_fields import selected as copied
        from .native_packed_value_fields import selected as packed
        from .native_owned_class_lists import selected as owned_field
        from .native_initialized_owned_fields import selected as initialized
        from .native_constant_field_projection import selected as constant
        seen = set()
        number = 0
        components = []
        for start in self.members:
            if start in seen:
                continue
            component, stack = set(), [start]
            while stack:
                key = stack.pop()
                if key in component:
                    continue
                component.add(key)
                stack.extend(self.members.get(key, ()))
            seen |= component
            components.append(component)
        for component in components:
            reason = next((self.invalid[key] for key in component if key in self.invalid), None)
            kinds = {self.kinds.get(key) for key in component}
            if reason is None and len(kinds) != 1:
                reason = 'members have different list types'
            if reason is None and not component & self.created:
                reason = 'no fresh allocation'
            if reason is None and not any(key[0] == 'field' for key in component):
                # Function-local matrices belong to the owned matrix places.
                reason = 'no instance field'
            if reason is None:
                for key in component:
                    if key[0] != 'field':
                        continue
                    owner = next(owner for owner in self.model.classes.values() if owner.index == key[1])
                    index = list(owner.fields).index(key[2])
                    if (owner.node.bases or getattr(owner, 'subclassed', False) or owner.node.decorator_list
                            or owner.node.keywords
                            or any(name in owner.methods for name in ('__getattr__', '__getattribute__', '__setattr__',
                                                                       '__delattr__', '__copy__', '__deepcopy__',
                                                                       '__reduce__', '__reduce_ex__', '__getstate__'))
                            or owned_object(self.model, owner) or value_selected(self.model, owner)
                            or copied(self.model, owner) or packed(self.model, owner)
                            or owned_field(self.model, owner, index) or initialized(self.model, owner, index)
                            or constant(self.model, owner, index)):
                        reason = 'the owning class keeps another field layout'
                        break
            if reason is None:
                # Iterated rows are copied once; their family must not change
                # while the loop runs, and the loop body runs no source code.
                for key, loop, plan in self.loops:
                    if key not in component:
                        continue
                    if not all(self.safe(plan, statement) for statement in loop.body):
                        reason = 'an iterated row loop can run source code'
                        break
                    inside = {id(child) for statement in loop.body for child in ast.walk(statement)}
                    if any(other in component and id(node) in inside for other, _, node in self.mutations):
                        reason = 'an iterated row can change during its loop'
                        break
            for key in component:
                self.reasons[key] = reason
            if reason is not None:
                continue
            kind = next(iter(kinds))
            depth, leaf = layout(kind)
            family = Family(number, kind, depth, leaf)
            family.inline = self.inline(component, leaf)
            number += 1
            for key in component:
                self.families[key] = family
                if key[0] == 'field':
                    owner = next(owner for owner in self.model.classes.values() if owner.index == key[1])
                    self.fields[owner.index, list(owner.fields).index(key[2])] = family
                    family.fields.add(key)
                else:
                    self.locals[key[1], key[2]] = family
                    family.locals.add(key)
        self.roots = {node: self.families[key] for node, key in self.roots.items() if key in self.families}


def prepare(model):
    model.row_field_families = Registry(model)


def _registry(model):
    return getattr(model, 'row_field_families', None)


def local_family(emitter, name):
    registry = _registry(emitter.model)
    return None if registry is None else registry.locals.get((emitter.plan.index, name))


def field_family(model, owner, index):
    registry = _registry(model)
    return None if registry is None else registry.fields.get((owner.index, index))


def leaf_type(emitter, family):
    """The inline carrier of a union leaf: its list alternative holds a plain Vec."""
    from .native_borrowed_list_rows import _row
    row = _row(family.leaf)
    parts = ['Vec<' + emitter.rust_type(row.element) + '>' if choice is row else emitter.rust_type(choice)
             for choice in family.leaf.alternatives]
    return f'ClassRowLeaf{len(parts)}<' + ','.join(parts) + '>'


def _inline_leaf(emitter, family, value):
    """Convert an ordinary union value (whose list is fresh) to the inline leaf."""
    from .native_borrowed_list_rows import _row
    from .native_types import union_variant
    row = _row(family.leaf)
    arms = []
    for number, choice in enumerate(family.leaf.alternatives):
        inner = 'class_row_take(item)' if choice is row else 'item'
        arms.append(f'{union_variant(family.leaf, choice)}(item)=>ClassRowLeaf{len(family.leaf.alternatives)}::V{number}({inner})')
    return f'match {value}{{{",".join(arms)}}}'


def vec_type(emitter, family, depth):
    if depth == 0:
        return leaf_type(emitter, family) if family.inline else emitter.rust_type(family.leaf)
    return 'Vec<' + vec_type(emitter, family, depth - 1) + '>'


def physical_type(emitter, family):
    return 'Rc<RefCell<' + vec_type(emitter, family, family.depth) + '>>'


# ----- emission ---------------------------------------------------------
def _local_place(emitter, node):
    from .native import _string
    name = emitter.model.resolved_name(emitter.plan, node)
    family = local_family(emitter, name)
    slot = emitter.slot(name, family.kind)
    message = ("UnboundLocalError: cannot access local variable '" + emitter.model.display_name(name)
               + "' where it is not associated with a value")
    return emitter.at(f'{slot}.as_ref().ok_or_else(||{_string(message)}.to_owned())', node)


def _rows(handle):
    """Shared access to a family's outer list without touching its borrow flag.

    A family handle is only borrowed mutably inside one store, append or row
    replacement, after every value and index of that statement is computed,
    so no read of the family can overlap such a borrow."""
    return f'(unsafe{{&*{handle}.as_ptr()}})'


def _read(handle):
    return f'unsafe{{{handle}.try_borrow_unguarded()}}.expect("already mutably borrowed")'


def _chain(emitter, root, levels, assigning=False):
    """Setup binding the root handle and checked offsets for ``levels``."""
    handle = emitter.fresh()
    code = f'let {handle}={_local_place(emitter, root)};'
    offsets = []
    for position, level in enumerate(levels):
        more, value = emitter.capture(emitter.expression(level.slice))
        offset = emitter.fresh()
        path = _rows(handle) + ''.join(f'[{item}]' for item in offsets)
        checked = f'class_index(&({emitter.number(value)}),({path}).len())'
        if assigning and position == len(levels) - 1:
            checked += '.map_err(|error|class_index_error(error,"IndexError: list assignment index out of range"))'
        code += more + f'let {offset}={emitter.at(checked, level)};'
        offsets.append(offset)
    return code, handle, offsets


def _levels(node):
    levels = []
    while isinstance(node, ast.Subscript):
        levels.append(node)
        node = node.value
    levels.reverse()
    return node, levels


def _take(emitter, family, depth, value):
    """Move a fresh ordinary nested list carrier into nested Vec rows."""
    if depth == 0:
        return _inline_leaf(emitter, family, value) if family.inline else value
    item = f'class_row_item_{depth}'
    inner = _take(emitter, family, depth - 1, item)
    taken = f'class_row_take({value})'
    if depth == 1 and not family.inline:
        return taken
    return f'{taken}.into_iter().map(|{item}|{inner}).collect::<Vec<_>>()'


def _leaf_list(emitter, family, node, extra):
    """The list carried by a union leaf ``member[..][k]`` for one more index, else None."""
    from .native_borrowed_list_rows import _row
    from .native_types import UnionType
    if type(family.leaf) is not UnionType or _row(family.leaf) is None:
        return None
    registry = _registry(emitter.model)
    if extra is not None and not registry.safe(emitter.plan, extra):
        return None
    return _row(family.leaf)


def _open_leaf(emitter, family, place, site, verb, length):
    """Borrow the list inside a union leaf at ``place`` (a reference).

    Inline leaves are only opened for reading; a store checks the leaf here
    and writes through a fresh mutable borrow afterwards."""
    from .native import _string
    from .native_types import union_variant
    from .native_borrowed_list_rows import _row, _SCALARS
    target = _row(family.leaf)
    arms = []
    for choice in family.leaf.alternatives:
        variant = union_variant(family.leaf, choice)
        if family.inline:
            variant = f'ClassRowLeaf{len(family.leaf.alternatives)}::V{family.leaf.alternatives.index(choice)}'
        if choice is target:
            opened = 'row' if family.inline else _read('row') if verb == 'borrow' else 'row.borrow_mut()'
            arms.append(f'{variant}(row)=>{opened}')
            continue
        name = _SCALARS[choice]
        message = (f"TypeError: object of type '{name}' has no len()" if length
                   else f"TypeError: '{name}' object does not support item assignment" if verb != 'borrow'
                   else f"TypeError: '{name}' object is not subscriptable")
        failure = emitter.at(f'Err::<(),String>({_string(message)}.to_owned())', site)
        arms.append(f'{variant}(_)=>{{{failure};unreachable!()}}')
    return f'match {place}{{{",".join(arms)}}}'


def _leaf_item(emitter, family, node, assigning):
    """Setup, borrowed leaf list guard name and checked offset for ``leaf[index]``."""
    root, levels = _levels(node.value)
    code, handle, offsets = _chain(emitter, root, levels)
    leaf = emitter.fresh()
    path = _rows(handle) + ''.join(f'[{item}]' for item in offsets)
    more, index = emitter.capture(emitter.expression(node.slice))
    guard, offset = emitter.fresh(), emitter.fresh()
    checked = f'class_index(&({emitter.number(index)}),{guard}.len())'
    if assigning:
        checked += '.map_err(|error|class_index_error(error,"IndexError: list assignment index out of range"))'
    opened = _open_leaf(emitter, family, leaf, node, 'borrow_mut' if assigning else 'borrow', False)
    mutable = 'mut ' if assigning and not family.inline else ''
    code += f'let {leaf}=&{path};{more}let {mutable}{guard}={opened};let {offset}={emitter.at(checked, node)};'
    if assigning and family.inline:
        # The checked leaf is reopened mutably for the store itself.
        variant = f'ClassRowLeaf{len(family.leaf.alternatives)}::V{family.leaf.alternatives.index(_leaf_list(emitter, family, node, None))}'
        rows, guard = emitter.fresh(), emitter.fresh()
        place = f'{rows}' + ''.join(f'[{item}]' for item in offsets)
        code += (f'let mut {rows}={handle}.borrow_mut();'
                 f'let {guard}=match &mut {place}{{{variant}(row)=>row,_=>unreachable!()}};')
    return code, guard, offset


def read(emitter, node):
    """Item reads, row lengths, row appends and iterated row copies."""
    from .native_classes import Expression
    registry = _registry(emitter.model)
    if registry is None or not registry.roots:
        return None
    if isinstance(node, ast.Subscript):
        root, levels = _levels(node)
        family = registry.roots.get(id(root))
        if family is None:
            return None
        if len(levels) == family.depth:
            assert not family.inline, 'an inline union leaf is observed whole'
            code, handle, offsets = _chain(emitter, root, levels)
            path = _rows(handle) + ''.join(f'[{item}]' for item in offsets)
            value = Expression('{' + code + f'({path}).clone()' + '}', family.leaf)
            wanted = emitter.kind(node)
            return Expression(emitter.coerce(value, wanted, node), wanted)
        if (len(levels) == family.depth + 1 and isinstance(node.ctx, ast.Load)
                and _leaf_list(emitter, family, node, node.slice) is not None):
            code, guard, offset = _leaf_item(emitter, family, node, False)
            element = _leaf_list(emitter, family, node, None).element
            value = Expression('{' + code + f'{guard}[{offset}].clone()' + '}', element)
            wanted = emitter.kind(node)
            return Expression(emitter.coerce(value, wanted, node), wanted)
        if id(node) in registry.snapshots and len(levels) == family.depth - 1:
            code, handle, offsets = _chain(emitter, root, levels)
            path = _rows(handle) + ''.join(f'[{item}]' for item in offsets)
            return Expression('{' + code + f'class_list(({path}).clone())' + '}', emitter.kind(node))
        return None
    if not isinstance(node, ast.Call) or len(node.args) != 1:
        return None
    if id(node) in registry.appends:
        row = node.func.value
        root, levels = _levels(row)
        family = registry.roots.get(id(root))
        if family is None:
            return None
        code, handle, offsets = _chain(emitter, root, levels)
        more, value = emitter.capture(emitter.expression(node.args[0]))
        stored = _take(emitter, family, 0, emitter.coerce(value, family.leaf, node.args[0]))
        path = f'{handle}.borrow_mut()' + ''.join(f'[{item}]' for item in offsets)
        return Expression('{' + code + more + f'{path}.push({stored});' + '}', emitter.kind(node))
    argument = node.args[0]
    if node.keywords or not isinstance(argument, ast.Subscript):
        return None
    root, levels = _levels(argument)
    family = registry.roots.get(id(root))
    if family is None or len(levels) > family.depth:
        return None
    from .native_owned_local_lists import static_builtin
    if not static_builtin(emitter, node.func, 'len'):
        return None
    if len(levels) == family.depth:
        if _leaf_list(emitter, family, argument, None) is None:
            return None
        code, handle, offsets = _chain(emitter, root, levels)
        leaf, guard = emitter.fresh(), emitter.fresh()
        path = _rows(handle) + ''.join(f'[{item}]' for item in offsets)
        opened = _open_leaf(emitter, family, leaf, node, 'borrow', True)
        return Expression('{' + code + f'let {leaf}=&{path};let {guard}={opened};class_from_usize({guard}.len())' + '}', 'int')
    code, handle, offsets = _chain(emitter, root, levels)
    path = _rows(handle) + ''.join(f'[{item}]' for item in offsets)
    return Expression('{' + code + f'class_from_usize(({path}).len())' + '}', 'int')


def _field_place(emitter, attribute, family):
    """(setup, instance code, field number, owner) of an instance field."""
    registry = _registry(emitter.model)
    owner = registry.owner_of(emitter.kind(attribute.value))
    name = emitter.model.resolved_name(emitter.plan, attribute)
    index = list(owner.fields).index(name)
    setup, instance = emitter.capture(emitter.expression(attribute.value))
    return setup, instance.code, index, owner


def _load_member(emitter, node, family):
    """Setup and a fresh handle clone of a whole member (Name or field)."""
    from .native import _string
    if isinstance(node, ast.Name):
        value = emitter.fresh()
        return f'let {value}=({_local_place(emitter, node)}).clone();', value
    setup, instance, index, owner = _field_place(emitter, node, family)
    message = f"AttributeError: '{owner.node.name}' object has no attribute '{list(owner.fields.values())[index].name}'"
    value = emitter.fresh()
    loaded = emitter.at(f'{_read(instance)}.field_{index}.clone().ok_or_else(||{_string(message)}.to_owned())', node)
    return setup + f'let {value}={loaded};', value


def _store_member(emitter, target, value, family):
    if isinstance(target, ast.Name):
        name = emitter.model.resolved_name(emitter.plan, target)
        return f'{emitter.slot(name, family.kind)}=Some({value}.clone());'
    setup, instance, index, _ = _field_place(emitter, target, family)
    return '{' + setup + f'({instance}).borrow_mut().field_{index}=Some({value}.clone());' + '}'


def statement(emitter, node):
    from .native_classes import Expression
    registry = _registry(emitter.model)
    if registry is None or not isinstance(node, ast.Assign) or id(node) not in registry.assignments:
        return None
    families = registry.families
    plan = emitter.plan
    # Parallel copies: evaluate every value, then bind left to right.
    if len(node.targets) == 1 and isinstance(node.targets[0], ast.Tuple) and isinstance(node.value, ast.Tuple):
        if not any(isinstance(target, ast.Name) and families.get(registry.key(plan, target)) is not None
                   for target in node.targets[0].elts):
            return None
        setup, values = '', []
        for target, value in zip(node.targets[0].elts, node.value.elts):
            family = families.get(registry.key(plan, target)) if isinstance(target, ast.Name) else None
            if family is not None:
                more, handle = _load_member(emitter, value, family)
                setup += more
                values.append((target, handle, family))
            else:
                more, captured = emitter.capture(emitter.expression(value))
                setup += more
                values.append((target, captured, None))
        code = setup
        for target, value, family in values:
            code += _store_member(emitter, target, value, family) if family is not None else emitter.assign(target, value)
        return '{' + code + '}'
    target = node.targets[0]
    if isinstance(target, ast.Subscript):
        root, levels = _levels(target)
        family = registry.roots.get(id(root))
        if family is None:
            return None
        if len(levels) == family.depth + 1:
            element = _leaf_list(emitter, family, target, target.slice)
            if element is None:
                return None
            before, value = emitter.capture(emitter.expression(node.value))
            stored = emitter.coerce(value, element.element, node)
            code, guard, offset = _leaf_item(emitter, family, target, True)
            return '{' + before + code + f'{guard}[{offset}]={stored};' + '}'
        before, value = emitter.capture(emitter.expression(node.value))
        depth = family.depth - len(levels)
        if depth == 0:
            stored = _take(emitter, family, 0, emitter.coerce(value, family.leaf, node))
        else:
            stored = _take(emitter, family, depth, value.code)
        code, handle, offsets = _chain(emitter, root, levels, assigning=True)
        path = f'{handle}.borrow_mut()' + ''.join(f'[{item}]' for item in offsets)
        return '{' + before + code + f'{path}={stored};' + '}'
    family = families.get(registry.key(plan, target))
    if family is None:
        return None
    value = node.value
    if isinstance(value, (ast.Name, ast.Attribute)) and families.get(registry.key(plan, value)) is family:
        setup, handle = _load_member(emitter, value, family)
    else:
        before, allocated = emitter.capture(emitter.expression(value))
        handle = emitter.fresh()
        setup = before + f'let {handle}=Rc::new(RefCell::new({_take(emitter, family, family.depth, allocated.code)}));'
    return '{' + setup + ''.join(_store_member(emitter, item, handle, family) for item in node.targets) + '}'


def reference(emitter, node):
    """A checked leaf place ``member[i]...[k]`` (offsets computed now)."""
    registry = _registry(emitter.model)
    if registry is None or not registry.roots or not isinstance(node, ast.Subscript):
        return None
    root, levels = _levels(node)
    family = registry.roots.get(id(root))
    if family is None or len(levels) != family.depth:
        return None
    assert not family.inline, 'an inline union leaf is observed whole'
    assigning = isinstance(node.ctx, ast.Store)
    code, handle, offsets = _chain(emitter, root, levels, assigning=assigning)
    return code, ('row_family_leaf', family, handle, tuple(offsets))


def load(emitter, reference, node, kind=None):
    from .native_classes import Expression
    _, family, handle, offsets = reference
    path = _rows(handle) + ''.join(f'[{item}]' for item in offsets)
    value = Expression(f'({path}).clone()', family.leaf)
    wanted = kind or emitter.kind(node)
    return Expression(emitter.coerce(value, wanted, node), wanted)


def store(emitter, reference, value, node):
    _, family, handle, offsets = reference
    before, captured = emitter.capture(value)
    stored = emitter.coerce(captured, family.leaf, node)
    path = f'{handle}.borrow_mut()' + ''.join(f'[{item}]' for item in offsets)
    return '{' + before + f'{path}={stored};' + '}'


RUNTIME = '''
fn class_row_take<T:Clone>(values:ClassList<T>)->Vec<T>{match Rc::try_unwrap(values){Ok(cell)=>cell.into_inner(),Err(shared)=>shared.borrow().clone()}}
'''


def runtime(model):
    """``class_row_take`` and the inline leaf enums the families use."""
    registry = _registry(model)
    arities = sorted({len(family.leaf.alternatives) for family in registry.families.values() if family.inline})
    enums = ''.join('#[derive(Clone)]\nenum ClassRowLeaf{0}<{1}>{{{2}}}\n'.format(
        arity, ','.join(f'T{n}' for n in range(arity)), ','.join(f'V{n}(T{n})' for n in range(arity)))
        for arity in arities)
    return RUNTIME + enums
