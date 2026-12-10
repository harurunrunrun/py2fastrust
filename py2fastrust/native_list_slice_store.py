"""``target[lower:upper:step] = iterable`` on typed lists.

Python evaluates the value, then the target list, then each present bound.
The right-hand list is read after the bounds and before the target's mutable
borrow, so a bound callback can alter its contents even for ``a[i:j] = a``.
A unit (or absent) step replaces the clamped range
with the new items and may change the length; any other step assigns
element-wise and requires equal sizes, as ``list.__setitem__`` does.
"""
import ast
from types import SimpleNamespace

from .native import _Expression, _Unsupported
from .native_types import SharedListType, deque_type, immutable, list_type
from .native_sequence_plans import element_type


def try_statement(g, node, environment):
    if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Subscript)
            and isinstance(node.targets[0].slice, ast.Slice)):
        return None
    from .native_nested_lists import kind_for
    target = node.targets[0]
    kind = kind_for(g, target.value, environment)
    if not list_type(kind) or deque_type(kind) or not immutable(element_type(kind)):return None
    value = g.expression(node.value, environment)
    if not list_type(value.kind) or deque_type(value.kind):
        raise _Unsupported("slice assignment currently consumes a resolved native list", node=node.value,
                           operation="list slice assignment", types=(("value", value.kind),),
                           proof="ordered iterable consumption and element conversion")
    from .native_typed_lists import _enable
    _enable(g)
    g.has_slices = True
    owner = g.expression(target.value, environment)
    element, source = element_type(owner.kind), element_type(value.kind)
    if not immutable(source):raise _Unsupported
    g.register_type(owner.kind)
    shared = isinstance(value.kind, SharedListType)
    items = g.temporary()
    lines = []
    if shared:
        retained = g.temporary()
        handle = value.code if value.owned else g.coerce(value, value.kind)
        lines.append(f"let {retained}={handle};")
    if value.owned and not shared:
        if source == element:copied = value.code
        else:
            item = g.temporary()
            converted = g.coerce(_Expression(item, source), element)
            copied = f"({value.code}).into_iter().map(|{item}|{converted}).collect::<Vec<_>>()"
    else:
        sequence = f"&({retained}.borrow())[..]" if shared else f"&({value.code})[..]"
        if source == element:copied = g.at(f"native_typed_copy({sequence})", node)
        else:
            item = g.temporary()
            converted = g.coerce(_Expression(f"{item}.clone()", source), element)
            copied = g.at(f"native_typed_mapped_copy({sequence},|{item}|{converted})", node)
    snapshot = f"let {items}:Vec<_>={copied};"
    if not shared:
        lines.append(snapshot)
    from .native_sequence_storage import capture_owned
    storage = capture_owned(g, owner, target.value, environment, mutates=True)
    lines.extend(storage.setup)
    bounds = []
    depth = len(g.iterating_lists)
    g.iterating_lists.extend(storage.forbidden_owners)
    try:
        for expression in (target.slice.lower, target.slice.upper, target.slice.step):
            if expression is None or isinstance(expression, ast.Constant) and expression.value is None:
                bounds.append("None")
                continue
            bound = g.expression(expression, environment)
            if bound.kind not in {"int", "bool", "int_bool"}:raise _Unsupported
            temporary = g.temporary()
            lines.append(f"let {temporary}={g.number(bound)};")
            bounds.append(f"Some(({temporary}) as i128)" if g.bits else
                          f"Some({temporary}.to_i128().unwrap_or_else(||if {temporary}.is_negative(){{i128::MIN}}else{{i128::MAX}}))")
    finally:
        del g.iterating_lists[depth:]
    indices, step = g.temporary(), g.temporary()
    lines.append(f"let {step}:Option<i128>={bounds[2]};")
    lines.append(f"let {indices}=" + g.at(f"native_slice_indices(({storage.read}).len(),{bounds[0]},{bounds[1]},{step})", node) + ";")
    if shared:
        lines.append(snapshot)
    lines.append(g.at(f"native_slice_assign({storage.mutable},{indices},{step}.map_or(true,|step|step==1),{items})", node) + ";")
    from .native_list_methods import _record_mutation
    _record_mutation(g, storage, SimpleNamespace(mutates=True, name="extend"), owner, environment)
    return "{" + "\n".join(lines) + "}", environment
