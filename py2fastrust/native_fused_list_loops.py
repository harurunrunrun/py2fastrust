"""Element-wise bitwise update loops over shared int lists run as one pass.

``for w in range(start, stop): a[w] ^= b[w]`` (also ``|=`` and ``&=``) reads
and writes one element per iteration through checked index, borrow and
binding steps. When every index of the range is a valid non-negative index of
both lists, the iterations before the last one are equivalent to a plain
slice loop: no element access fails, bitwise operators on fixed-width ints
cannot overflow, and an aliased ``a is b`` reads each element before writing
it, as the source does. The ordinary loop then runs the final iteration, so
the loop variable, the loop-edge bindings and every error path are those of
the unfused loop. Any other range, list length or borrow state runs the
ordinary loop unchanged.
"""
import ast
import re

_OPERATORS = {ast.BitXor: '^', ast.BitOr: '|', ast.BitAnd: '&'}


def _shared_int_list(g, name, environment):
    from .native import _Binding, _MaybeInfo
    from .native_types import SharedListType
    binding = environment.get(name)
    if not isinstance(binding, _Binding) or isinstance(binding.info, _MaybeInfo):return None
    if not isinstance(binding.kind, SharedListType) or binding.kind.element != 'int':return None
    return binding.slot


def _plan(g, node, environment):
    if not g.bits or node.orelse or len(node.body) != 1 or not isinstance(node.target, ast.Name):return None
    call = node.iter
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and 1 <= len(call.args) <= 2 and not call.keywords):return None
    if any(isinstance(argument, ast.Starred) for argument in call.args):return None
    from .references import BuiltinIdentity, callable_reference
    if callable_reference(g, call.func, environment) != BuiltinIdentity('range'):return None
    statement = node.body[0]
    if not (isinstance(statement, ast.AugAssign) and type(statement.op) in _OPERATORS):return None
    target, value, index = statement.target, statement.value, node.target.id
    for access in (target, value):
        if not (isinstance(access, ast.Subscript) and isinstance(access.value, ast.Name)
                and isinstance(access.slice, ast.Name) and access.slice.id == index):return None
    if index in {target.value.id, value.value.id}:return None
    left = _shared_int_list(g, target.value.id, environment)
    right = _shared_int_list(g, value.value.id, environment)
    if left is None or right is None:return None
    return left, right, _OPERATORS[type(statement.op)]


def fuse(g, node, environment, lowered):
    """Return ``lowered`` with its range iterator advanced past a fused prefix."""
    plan = _plan(g, node, environment)
    if plan is None or lowered is None:return lowered
    code, joined = lowered
    headers = re.findall(r"\bfor (\w+) in (\w+) \{", code)
    if len(headers) != 1:return lowered
    iterator = headers[0][1]
    alias = re.search(r"\blet " + iterator + r" = (\w+);", code)
    if alias is None or not re.search(r"\blet " + alias[1] + r" = \(\w+\.\.\w+\);", code):return lowered
    left, right, operator = plan
    r, a, b, s, last, x, y, p, q = (g.temporary() for _ in range(9))
    fused = (f"{{let mut {r}={iterator};let {a}=&{left};let {b}=&{right};"
             f"if {r}.start>=0&&{r}.start.checked_add(1).is_some_and(|next|{r}.end>next){{"
             f"let {s}={r}.start as usize;let {last}=({r}.end-1) as usize;"
             f"if std::rc::Rc::ptr_eq({a},{b}){{if let Ok(mut {x})={a}.try_borrow_mut(){{if {last}<{x}.len(){{"
             f"for {p} in {x}[{s}..{last}].iter_mut(){{*{p}=*{p}{operator}*{p};}}{r}.start={last} as NativeInt;}}}}}}"
             f"else if let (Ok(mut {x}),Ok({y}))=({a}.try_borrow_mut(),{b}.try_borrow()){{if {last}<{x}.len()&&{last}<{y}.len(){{"
             f"for ({p},{q}) in {x}[{s}..{last}].iter_mut().zip({y}[{s}..{last}].iter()){{*{p}=*{p}{operator}*{q};}}"
             f"{r}.start={last} as NativeInt;}}}}}}{r}}}")
    code = code.replace(f"for {headers[0][0]} in {iterator} {{", f"for {headers[0][0]} in {fused} {{", 1)
    return code, joined
