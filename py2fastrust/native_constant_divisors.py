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
    # A 128-bit remainder or quotient by a constant is a library call; a
    # dividend that fits 64 bits takes the much cheaper 64-bit operation, which
    # gives the same value for any divisor except -1.
    wide = (not narrow and -(1 << 63) <= int(divisor) < (1 << 63) and int(divisor) != -1
            and (getattr(emitter, 'bits', None) == 128 or getattr(getattr(emitter, 'model', None), 'integer', None) == 'i128'))
    def apply(operation):
        if not wide:return f'class_dividend.{operation}({literal})'
        return (f'(if (class_dividend as i64) as NativeInt==class_dividend{{((class_dividend as i64).{operation}({int(divisor)}_i64)) as NativeInt}}'
                f'else{{class_dividend.{operation}({literal})}})')
    remainder = 'class_divisor_remainder'
    adjustment = f'{remainder}!=0&&({remainder}<0)!=({literal}<0)'
    symbol = '%' if isinstance(operator, ast.Mod) else '/'
    def unsigned(result):
        # Every rounding rule agrees for a nonnegative dividend and a positive
        # divisor, and unsigned division by a constant is cheaper than the
        # signed form, so a nonnegative dividend that fits u64 takes it.
        if not 0 < int(divisor) < (1 << 63):return result
        guard = ('(class_dividend as u64) as NativeInt==class_dividend' if wide
                 else 'class_dividend>=0')
        return (f'if {guard}{{((class_dividend as u64){symbol}{int(divisor)}_u64) as NativeInt}}'
                f'else{{{result}}}')
    from .native_arithmetic import rust
    if rust():
        # Truncating division needs no sign correction.
        operation = 'wrapping_rem' if isinstance(operator, ast.Mod) else 'wrapping_div'
        result = apply(operation)
        if narrow:result = f'({result}) as NativeInt'
        return (f'{{let class_dividend={a};let class_checked_divisor={b};'
                f'let _=class_checked_divisor;{unsigned(result)}}}')
    if isinstance(operator, ast.Mod):
        result = f'if {adjustment}{{{remainder}.wrapping_add({literal})}}else{{{remainder}}}'
    else:
        result = (f'let class_divisor_quotient={apply("wrapping_div")};'
                  f'if {adjustment}{{class_divisor_quotient.wrapping_sub(1)}}else{{class_divisor_quotient}}')
    if narrow:result=f'({result}) as NativeInt'
    fallback = f'let {remainder}={apply("wrapping_rem")};{result}'
    return (f'{{let class_dividend={a};let class_checked_divisor={b};'
            f'let _=class_checked_divisor;{unsigned(fallback)}}}')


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
    table, reads = cached[1:3]
    try:ordinal = unit.ordinal(node)
    except (KeyError, AttributeError):return None
    if reads.get(ordinal) != 0:return None
    return table.get(_binding_name(unit, node))


def prelude_length(unit):
    """How many leading main-module statements cannot run user code."""
    if unit is None or not hasattr(unit, 'bindings'):return 0
    cached = _MODULE_CONSTANTS.get(id(unit))
    if cached is None or cached[0] is not unit:
        cached = (unit, *_module_constants(unit))
        _MODULE_CONSTANTS.clear()
        _MODULE_CONSTANTS[id(unit)] = cached
    return cached[4]


def settled_module_function(unit, node, caller=None):
    """The top-level ``def`` that a module-global read of ``node`` must observe.

    The name has exactly one binding, an undecorated main-module definition.
    It is present during the prelude or when invoked from a function introduced
    by a later top-level statement of the same module.
    """
    if unit is None or not hasattr(unit, 'bindings'):return None
    module_constant(unit, node)
    cached = _MODULE_CONSTANTS.get(id(unit))
    if cached is None or cached[0] is not unit:return None
    reads, functions, _, definitions, positions = cached[2:]
    try:ordinal = unit.ordinal(node)
    except (KeyError, AttributeError):return None
    if reads.get(ordinal) != 0:return None
    name = _binding_name(unit, node)
    early = functions.get(name)
    if early is not None:
        return early
    if not isinstance(caller,ast.FunctionDef) or caller not in positions:
        return None
    definition = definitions.get(name)
    if definition is not None and positions[definition] < positions[caller]:
        return definition
    return None


def _binding_name(unit, node):
    """The binding-table name: linked programs qualify module globals by module."""
    resolved = getattr(unit, 'name_for', None)
    if resolved is None:return node.name if isinstance(node, ast.FunctionDef) else node.id
    try:return resolved(node)
    except KeyError:return None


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
                return {}, {binding.node: binding.owner for binding in unit.bindings if binding.role == 'load'}, {}, 0, {}, {}
        for binding in unit.bindings:
            if binding.owner == 0 and binding.role not in {'load', 'parameter'}:
                stores.setdefault(binding.name, []).append(binding)
        for statement in unit.tree.body:
            if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name)):
                continue
            name = _binding_name(unit, statement.targets[0])
            found = stores.get(name, ())
            if len(found) != 1 or found[0].node != unit.ordinal(statement.targets[0]) or found[0].role != 'store':continue
            value = statement.value
            negative = isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub)
            literal = value.operand if negative else value
            if isinstance(literal, ast.Constant) and type(literal.value) is int:
                table[name] = -literal.value if negative else literal.value
        functions = {}
        prelude = _Prelude(unit, stores)
        count = 0
        for statement in unit.tree.body:
            if not prelude.statement(statement):break
            count += 1
            if isinstance(statement, ast.FunctionDef):
                name = _binding_name(unit, statement)
                found = stores.get(name, ())
                if len(found) == 1 and found[0].role == 'definition' and found[0].node == unit.ordinal(statement):
                    functions[name] = statement
        reads = {binding.node: binding.owner for binding in unit.bindings if binding.role == 'load'}
        positions={}
        definitions={}
        if not getattr(unit,'exec_units',()) and len(getattr(unit,'executable_source_units',(unit,)))==1:
            positions={statement:i for i,statement in enumerate(unit.tree.body)}
            for statement in positions:
                if not isinstance(statement,ast.FunctionDef) or statement.decorator_list:
                    continue
                name=_binding_name(unit,statement)
                found=stores.get(name,())
                if len(found)==1 and found[0].role=='definition' and found[0].node==unit.ordinal(statement):
                    definitions[name]=statement
        return table, reads, functions, count, definitions, positions


def _inert(node):
    """An expression whose evaluation cannot run user code."""
    if isinstance(node, ast.Constant):return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):return _inert(node.operand)
    if isinstance(node, (ast.Name, ast.Attribute)):return True
    if isinstance(node, (ast.Tuple, ast.List)):return all(_inert(item) for item in node.elts)
    return False


_SAFE_BUILTINS = frozenset({'int', 'float', 'str', 'bool', 'bytes', 'list', 'tuple', 'range', 'len', 'abs',
                            'min', 'max', 'sum', 'map', 'zip', 'enumerate', 'divmod', 'pow', 'chr', 'ord',
                            'print', 'input'})
_TEXT_METHODS = frozenset({'split', 'strip', 'rstrip', 'lstrip', 'decode', 'encode'})


class _Prelude:
    """Top-level statements that cannot run user code.

    Beyond literal bindings, calls are allowed to unshadowed builtins and to
    natively implemented modules when every argument is itself built only from
    literals, such builtins and such calls. No user object can reach them, so
    no user function, method or dunder can execute.
    """
    def __init__(self, unit, stores):
        self.unit = unit
        self.stores = stores
        self.native_modules = getattr(unit, 'native_imports', frozenset())
        self.native_names = set()

    def single(self, node):
        name = _binding_name(self.unit, node)
        return name is not None and len(self.stores.get(name, ())) == 1

    def builtin(self, node):
        return (isinstance(node, ast.Name) and node.id in _SAFE_BUILTINS
                and _binding_name(self.unit, node) == node.id and node.id not in self.stores)

    def native(self, node):
        while isinstance(node, ast.Attribute):node = node.value
        return isinstance(node, ast.Name) and node.id in self.native_names and self.single(node)

    def value(self, node):
        if isinstance(node, ast.Constant):return True
        if isinstance(node, ast.UnaryOp):return self.value(node.operand)
        if isinstance(node, ast.BinOp):return self.value(node.left) and self.value(node.right)
        if isinstance(node, (ast.Tuple, ast.List)):return all(self.value(item) for item in node.elts)
        if isinstance(node, ast.Name):return self.builtin(node)
        return self.call(node)

    def call(self, node):
        if not isinstance(node, ast.Call):return False
        if not all(self.value(item) for item in node.args):return False
        if not all(keyword.arg is not None and self.value(keyword.value) for keyword in node.keywords):return False
        callee = node.func
        if self.builtin(callee) or self.native(callee):return True
        if not (isinstance(callee, ast.Attribute) and callee.attr in _TEXT_METHODS):return False
        receiver = callee.value
        return (isinstance(receiver, ast.Constant) and type(receiver.value) in (str, bytes)) or self.call(receiver)

    def statement(self, statement):
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                if alias.name in self.native_modules and '.' not in alias.name:
                    self.native_names.add(alias.asname or alias.name)
            return True
        if isinstance(statement, ast.ImportFrom):
            if statement.level == 0 and statement.module in self.native_modules:
                self.native_names.update(alias.asname or alias.name for alias in statement.names if alias.name != '*')
            return True
        if _before_any_user_code(statement):return True
        if isinstance(statement, ast.Expr):return self.call(statement.value)
        if isinstance(statement, ast.Assign):
            names = all(isinstance(target, ast.Name) or isinstance(target, ast.Tuple)
                        and all(isinstance(item, ast.Name) for item in target.elts) for target in statement.targets)
            return names and (_inert(statement.value) or self.value(statement.value))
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
    prelude = _MODULE_CONSTANTS[id(unit)][4]
    for index, statement in enumerate(tree.body):
        if index >= prelude:return None
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name) and statement.targets[0].id == node.id):
            return value
    return None
