"""Fixed-width integer division with a separately proved successful divisor.

Operand code is always evaluated in Python order. A singleton value fact does
not establish presence or permit dropping the original checked operand read.
"""
import ast


def code(emitter, operator, left, right, divisor, *, narrow=False):
    if not isinstance(operator, (ast.Mod, ast.FloorDiv)) or divisor == 0:
        return None
    if left.kind not in {'int', 'bool', 'int_bool'} or right.kind not in {'int', 'bool', 'int_bool'}:
        return None
    literal = f'({int(divisor)}_i64)'if narrow else emitter.literal(int(divisor))
    a, b = emitter.number(left), emitter.number(right)
    if narrow:a=f'({a}) as i64'
    remainder = 'class_divisor_remainder'
    adjustment = f'{remainder}!=0&&({remainder}<0)!=({literal}<0)'
    if isinstance(operator, ast.Mod):
        result = f'if {adjustment}{{{remainder}.wrapping_add({literal})}}else{{{remainder}}}'
    else:
        result = (f'let class_divisor_quotient=class_dividend.wrapping_div({literal});'
                  f'if {adjustment}{{class_divisor_quotient.wrapping_sub(1)}}else{{class_divisor_quotient}}')
    if narrow:result=f'({result}) as NativeInt'
    return (f'{{let class_dividend={a};let class_checked_divisor={b};'
            f'let _=class_checked_divisor;let {remainder}=class_dividend.wrapping_rem({literal});{result}}}')


def frame(emitter, operator, left, right, node, wanted):
    if emitter.model.integer not in {'i64', 'i128'}:
        return None
    registry = getattr(emitter.model, 'scalar_heap_constants', None)
    operand = node.right if isinstance(node, ast.BinOp) else node.value if isinstance(node, ast.AugAssign) else None
    if registry is None or registry.reason is not None or operand is None:
        return None
    fact = registry.graph.constant(registry.expr(emitter.plan, operand))
    if fact is None or fact.kind not in {'int', 'bool'}:
        return None
    narrow=False
    if emitter.model.integer=='i128'and isinstance(node,ast.BinOp)and isinstance(operator,ast.Mod):
        from .native_scalar_constant_facts import Scalar
        dividend=registry.graph.values.get(registry.expr(emitter.plan,node.left))
        narrow=(isinstance(dividend,Scalar)and dividend.kind in{'int','bool'}
                and -(1<<63)<=dividend.low<=dividend.high<1<<63 and -(1<<63)<=fact.low<1<<63)
    result = code(emitter, operator, left, right, fact.low,narrow=narrow)
    return None if result is None else emitter.encoded(result, 'int', wanted, node)


def module_constant(unit, node):
    """The integer value of a module name bound exactly once by ``NAME = <int literal>``.

    Callers use it only for reads already proved definitely bound, so the
    single binding has executed and no other store, deletion or global write
    can have changed the value.
    """
    if unit is None or not hasattr(unit, 'bindings'):return None
    cached = _MODULE_CONSTANTS.get(id(unit))
    if cached is None or cached[0] is not unit:
        cached = (unit, *_module_constants(unit))
        _MODULE_CONSTANTS.clear()
        _MODULE_CONSTANTS[id(unit)] = cached
    _, table, reads = cached
    try:ordinal = unit.ordinal(node)
    except (KeyError, AttributeError):return None
    if reads.get(ordinal) != 0:return None
    return table.get(node.id)


_MODULE_CONSTANTS = {}
_NAMESPACE_WRITERS = frozenset({'globals', 'vars', 'locals', 'exec', 'eval', 'compile', 'setattr', '__import__', 'delattr'})


def _module_constants(unit):
    if True:
        table = {}
        stores = {}
        # Namespace writers outside ordinary bindings could rebind any name.
        for node in ast.walk(unit.tree):
            if (isinstance(node, ast.Name) and node.id in _NAMESPACE_WRITERS
                    or isinstance(node, ast.Attribute) and node.attr in {'modules', '__dict__'}
                    or isinstance(node, (ast.Import, ast.ImportFrom)) and any(
                        alias.name == '__main__' for alias in node.names)
                    or isinstance(node, ast.ImportFrom) and node.module == '__main__'):
                return {}, {binding.node: binding.owner for binding in unit.bindings if binding.role == 'load'}
        for binding in unit.bindings:
            if binding.owner == 0 and binding.role not in {'load', 'parameter'}:
                stores.setdefault(binding.name, []).append(binding)
        for statement in unit.tree.body:
            if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name)):
                continue
            name = statement.targets[0].id
            found = stores.get(name, ())
            if len(found) != 1 or found[0].node != unit.ordinal(statement.targets[0]) or found[0].role != 'store':continue
            value = statement.value
            negative = isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub)
            literal = value.operand if negative else value
            if isinstance(literal, ast.Constant) and type(literal.value) is int:
                table[name] = -literal.value if negative else literal.value
        reads = {binding.node: binding.owner for binding in unit.bindings if binding.role == 'load'}
        return table, reads


def _inert(node):
    """An expression whose evaluation cannot run user code."""
    if isinstance(node, ast.Constant):return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):return _inert(node.operand)
    if isinstance(node, (ast.Name, ast.Attribute)):return True
    if isinstance(node, (ast.Tuple, ast.List)):return all(_inert(item) for item in node.elts)
    return False


def _before_any_user_code(statement):
    if isinstance(statement, (ast.Import, ast.ImportFrom)):return True
    if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):return True
    if isinstance(statement, ast.FunctionDef):
        defaults = statement.args.defaults + [item for item in statement.args.kw_defaults if item is not None]
        return not statement.decorator_list and not statement.returns and all(_inert(item) for item in defaults)
    if isinstance(statement, ast.Assign):
        return all(isinstance(target, ast.Name) for target in statement.targets) and _inert(statement.value)
    return False


def settled_module_constant(unit, node):
    """The value of a main-module integer constant that is bound before any user code can run.

    The name has exactly one plain ``NAME = <int literal>`` binding, and every
    earlier top-level statement only imports, documents, defines undecorated
    functions or binds inert values. No function or class body can execute
    before the binding, so every read of the name from any scope observes it.
    """
    value = module_constant(unit, node)
    if value is None:return None
    tree = getattr(unit, 'tree', None) or getattr(getattr(unit, 'main', None), 'tree', None)
    if tree is None:return None
    for statement in tree.body:
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name) and statement.targets[0].id == node.id):
            return value
        if not _before_any_user_code(statement):return None
    return None
