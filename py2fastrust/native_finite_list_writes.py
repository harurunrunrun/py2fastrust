"""Indexed stores for finite builtin receiver alternatives.

A receiver whose alternatives are all immutable builtins (tuple, str, bytes,
numbers, None, functions) always reports the assignment TypeError.

The captured receiver and index keep their original value identities. Each
mutable arm retains its actual element layout; immutable arms report
Python's assignment error after target operand evaluation.
"""
from .native_types import alternatives

IMMUTABLE = frozenset({'tuple', 'tuple_sequence', 'str', 'bytes',
                       'int', 'bool', 'int_bool', 'float', 'none', 'function'})
MUTABLE = frozenset({'list', 'deque', 'array'})
TARGETS = IMMUTABLE | MUTABLE
INDICES = IMMUTABLE | {'list', 'range'}


def supported(owner, index):
    from .native_classes import domain
    from .native_unions import union_kind
    kinds = alternatives(owner)
    if (not kinds or index is None or not all(domain(kind) in TARGETS for kind in kinds)
            or not all(domain(kind) in INDICES for kind in alternatives(index))):
        return False
    if any(domain(kind) in MUTABLE for kind in kinds):
        if union_kind(owner):
            return True
        return domain(owner) == 'list' and (union_kind(index) or index not in {'int', 'bool', 'int_bool'})
    # Every receiver alternative is immutable: the store always raises TypeError.
    return True


def analyze(model, plan, node, owner, index, value, *, index_node=None):
    from .native_classes import Cell, domain, shape
    from .native_types import EMPTY
    from .native_union_sequences import branches, INTEGRAL
    index_kind = shape(index)
    if not supported(shape(owner), index_kind if index_kind is not None else 'int'):
        return False
    if index_kind is None and model.final:
        return False
    # Store constraints belong to every feasible mutable receiver allocation.
    # They do not certify that this particular execution chooses that arm.
    may_store = index_kind is None or any(kind in INTEGRAL for kind in alternatives(index_kind))
    # The read cell retained by an augmented assignment includes immutable
    # receiver read results too. Its destination is a different ABI: a mutable
    # sequence element. Never overwrite/unify that old read cell with this view.
    result = model.cell(plan, node, identity='finite_list_write_destination')
    destinations = []
    from .native_list_positions import store
    for member in branches(owner):
        kind = shape(member)
        tag = domain(kind)
        if tag == 'list':
            element = member.args[0]
            if may_store:
                model.contribute(element, value, node)
                store(model, member, index_node if index_node is not None else getattr(node, 'slice', None), value, node)
        elif tag == 'deque':
            element = kind.record.element
            if may_store:
                model.deques._contribute(element, value, node)
        elif tag == 'array':
            element = model.cell(plan, node, kind.element, identity=('finite_array_write_element', kind.element))
        else:
            continue
        destinations.append(element)
    for element in destinations:
        if not model.namespace.contribute(result, element, node, force=True):
            model.contribute(result, element, node)
    if not destinations:
        model.contribute(result, Cell(EMPTY), node)
    model.remember(plan, node, result)
    return True


def requires_frames(unit, analysis):
    """Select builtin alternative storage before emission, without a retry."""
    import ast
    from .native_constraints import Allocation, TupleValue
    from .native_positional_selection import Provenance
    from .native_classes import domain
    flow = Provenance(analysis.heap)
    targets = [node for node in ast.walk(unit.tree)
               if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store)
               and not isinstance(node.slice, ast.Slice)]
    for facts in analysis.scopes.values():
        for node in targets:
            if supported(facts.expressions.get(unit.ordinal(node.value)),
                         facts.expressions.get(unit.ordinal(node.slice))):
                return True
            # Mutation can leave the coarse element kind unresolved before
            # this capability is selected. Canonical solved allocation/atom
            # alternatives suffice to choose analysis, never to certify a
            # storage ABI or operation. The typed model still solves both.
            index = facts.expressions.get(unit.ordinal(node.slice))
            from .native_constraints import IteratorValue
            index_value=facts.values.get(unit.ordinal(node.slice))
            iterable_index=(index is None and index_value is not None
                and not index_value.unknown and not index_value.unbound
                and any(isinstance(value,IteratorValue)for value in index_value.alternatives))
            if not iterable_index and(index is None or any(domain(kind) not in INDICES for kind in alternatives(index))):
                continue
            members = flow.resolve(facts.values.get(unit.ordinal(node.value)))
            if not members:
                continue
            lists = [member for member in members if isinstance(member, Allocation) and member.category == 'list']
            other = [member for member in members if member not in lists]
            if lists and not other and(iterable_index or any(kind not in {'int','bool','int_bool'}for kind in alternatives(index))):
                return True
            if lists and other and all(
                    isinstance(member, str) and member in IMMUTABLE - {'tuple', 'tuple_sequence'}
                    or isinstance(member, TupleValue)
                    or isinstance(member, Allocation) and member.category == 'tuple_sequence'
                    for member in other):
                return True
    return False


def emit(emitter, node, owner, index, value):
    from .native_classes import Expression, domain
    from .native_unions import project, union_kind
    from .native_class_builtins import _error, _type_name
    from .native_union_sequences import INTEGRAL
    if union_kind(owner.kind):
        return Expression(project(owner.kind, owner.code, lambda kind, code:
            emit(emitter, node, Expression(code, kind, owned=False), index, value).code), 'none')
    tag = domain(owner.kind)
    if tag not in MUTABLE:
        return _error(emitter, node, 'none',
            'format!("TypeError: \'{}\' object does not support item assignment",'
            + _type_name(emitter, owner, node) + ')')
    if union_kind(index.kind):
        return Expression(project(index.kind, index.code, lambda kind, code:
            emit(emitter, node, owner, Expression(code, kind, owned=False), value).code), 'none')
    if tag == 'array':
        from .native_arrays import emit_index
        return emit_index(emitter, node, owner, index, value=value)
    if tag == 'deque':
        return emitter.model.deques.indexes.emit(emitter, node, owner, index, 'none', value)
    if domain(index.kind) not in INTEGRAL:
        return _error(emitter, node, 'none',
            'format!("TypeError: list indices must be integers or slices, not {}",'
            + _type_name(emitter, index, node) + ')')
    code = 'class_list_set(&' + owner.code + ',&(' + emitter.number(index) + '),'
    code += emitter.coerce(value, owner.kind.element, node) + ')'
    return Expression(emitter.at(code, node), 'none')
