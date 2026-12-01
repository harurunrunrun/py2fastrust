"""Recursive source functions on the scalar path.

A recursive call of the specialization being generated uses the result kind
the constraint solver summarized for it; the generated result kind must equal
it. Every source call checks the logical depth first, like CPython with the
default recursion limit of 1000, and raises RecursionError at the call line.
The program runs on a thread whose stack holds that many native frames.
"""
import ast


LIMIT = 1000
# Deepest admitted sys.setrecursionlimit: every frame gets a stack share of
# at least STACK_BYTES / SCALAR_LIMIT; deeper limits keep resumable frames.
SCALAR_LIMIT = 100000

RUNTIME = r'''
static NATIVE_DEPTH: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
static NATIVE_LIMIT: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(%d);
fn native_recursion_limit_set(limit: usize) {
    NATIVE_LIMIT.store(limit, std::sync::atomic::Ordering::Relaxed);
}
struct NativeDepth;
impl Drop for NativeDepth {
    #[inline(always)]
    fn drop(&mut self) {
        use std::sync::atomic::Ordering::Relaxed;
        NATIVE_DEPTH.store(NATIVE_DEPTH.load(Relaxed) - 1, Relaxed);
    }
}
#[inline(always)]
fn native_depth_enter() -> NativeDepth {
    use std::sync::atomic::Ordering::Relaxed;
    NATIVE_DEPTH.store(NATIVE_DEPTH.load(Relaxed) + 1, Relaxed);
    NativeDepth
}
#[inline(always)]
fn native_depth_check(line: usize, function: &'static str) -> Result<(), NativeError> {
    // The module frame is the first of the limit's frames.
    if NATIVE_DEPTH.load(std::sync::atomic::Ordering::Relaxed) + 1 >= NATIVE_LIMIT.load(std::sync::atomic::Ordering::Relaxed) {
        return Err(native_error("RecursionError: maximum recursion depth exceeded".into(), line, function));
    }
    Ok(())
}
''' % LIMIT

# Generated frames are small; a deep reservation only maps address space.
STACK_BYTES = 1 << 30


def _own_returns(node):
    pending = list(node.body)
    while pending:
        item = pending.pop()
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):continue
        if isinstance(item, ast.Return):yield item
        pending.extend(child for child in ast.iter_child_nodes(item) if isinstance(child, (ast.stmt, ast.excepthandler)))


def predicted_result(specializations, function, local):
    """The solved result kind of this specialization, or None if unknown."""
    facts = local.constraint_facts
    unit = specializations.source_unit
    if facts is None or unit is None:return None
    from .native_expression_results import join_layouts
    kinds = []
    for item in _own_returns(function.node):
        if item.value is None:
            kinds.append("none")
            continue
        kind = facts.expressions.get(unit.ordinal(item.value))
        if kind is None:return None
        kinds.append(kind)
    last = function.node.body[-1] if function.node.body else None
    if not isinstance(last, (ast.Return, ast.Raise)):kinds.append("none")
    result = None
    from .native import kind_tag
    for kind in sorted(set(kinds), key=kind_tag):
        result = kind if result is None else join_layouts(result, kind)
        if result is None:return None
    return result or "none"


def wrap_main(source):
    """Run the generated main on a thread with a deep native stack."""
    marker = "fn main() {"
    if source.count(marker) != 1:raise RuntimeError("one generated main is expected")
    source = source.replace(marker, "fn native_program_main() {")
    return (source + "\nfn main() {\n"
            f"    let program = std::thread::Builder::new().stack_size({STACK_BYTES}).spawn(native_program_main).expect(\"native program thread\");\n"
            "    if program.join().is_err() { std::process::exit(101); }\n}\n")


def limits(unit):
    """Constant sys.setrecursionlimit arguments in the program, or None if any
    call is not a plain constant."""
    import ast as _ast
    found = []
    for node in _ast.walk(unit.tree):
        if (isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute)
                and node.func.attr == 'setrecursionlimit'):
            argument = node.args[0] if len(node.args) == 1 and not node.keywords else None
            if not (isinstance(argument, _ast.Constant) and type(argument.value) is int):
                from .native_module_calls import _constant_integer
                value = _constant_integer(argument) if argument is not None else None
                if value is None:return None
                found.append(value)
            else:found.append(argument.value)
    return found
