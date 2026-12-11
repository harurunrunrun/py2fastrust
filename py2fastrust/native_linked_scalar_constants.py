"""Propagate a fixed-width scalar published before its importing module's function."""
import ast
from collections import defaultdict
import operator


_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
    ast.BitXor: operator.xor,
    ast.LShift: operator.lshift,
    ast.RShift: operator.rshift,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Invert: operator.invert}
_OBSERVERS = {
    'eval', 'exec', 'compile', 'globals', 'locals', 'vars', 'getattr', 'setattr', 'delattr',
    '__import__', '__builtins__', '__setattr__', '__delattr__', 'settrace', 'setprofile',
    '_getframe', '_current_frames',
}
_NAMESPACE_ATTRIBUTES = _OBSERVERS | {'modules', '__dict__', '__globals__'}


def integer(node, bits):
    if isinstance(node, ast.Constant) and type(node.value) is int:
        value = node.value
    elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        operand = integer(node.operand, bits)
        if operand is None:
            return None
        value = _UNARY[type(node.op)](operand)
    elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = integer(node.left, bits), integer(node.right, bits)
        if left is None or right is None:
            return None
        if isinstance(node.op, (ast.LShift, ast.RShift)) and not 0 <= right < bits:
            return None
        value = _BINARY[type(node.op)](left, right)
    else:
        return None
    limit = 1 << (bits - 1)
    return value if -limit <= value < limit else None


class Publications:
    def __init__(self, model):
        self.values = {}
        self.functions = {}
        unit = model.unit
        roots = getattr(unit, 'module_roots', {})
        if not roots or model.integer not in {'i64', 'i128'} or getattr(unit,'exec_units',()):
            return
        nodes = tuple(model.iter_nodes())
        if any((isinstance(node, ast.Name) and node.id in _OBSERVERS)
               or (isinstance(node, ast.Attribute) and node.attr in _NAMESPACE_ATTRIBUTES)
               or (isinstance(node, ast.alias) and node.name in _OBSERVERS)
               for node in nodes):
            return
        attribute_writes = {node.attr for node in nodes if isinstance(node, ast.Attribute)
                            and isinstance(node.ctx, (ast.Store, ast.Del))}
        writes = defaultdict(list)
        for binding in unit.bindings:
            if binding.role not in {'load', 'parameter'}:
                writes[binding.name].append(binding)
        bits = int(model.integer[1:])
        for source in unit.source_units:
            owner = roots[source.name]
            for index, statement in enumerate(source.tree.body):
                if isinstance(statement, ast.FunctionDef) and not statement.decorator_list:
                    self.functions[id(statement)] = owner, index
                if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                        and isinstance(statement.targets[0], ast.Name)):
                    continue
                target = statement.targets[0]
                if target.id in attribute_writes:
                    continue
                ordinal = unit.node_ordinals.get(id(target))
                binding = unit.binding_for(target) if ordinal is not None else None
                if binding is None or binding.owner != owner or writes[binding.name] != [binding]:
                    continue
                value = integer(statement.value, bits)
                if value is not None:
                    self.values[binding.name] = owner, index, value


def value(model, plan, node):
    if not isinstance(node, ast.Name) or not getattr(model.unit, 'module_roots', None):
        return None
    namespace = model.namespace
    if not namespace.owns(plan, node):
        return None
    name = model.resolved_name(plan, node)
    if name not in namespace.active or dict(namespace.fields()).get(name) != 'int':
        return None
    registry = getattr(model, 'linked_scalar_publications', None)
    if registry is None:
        registry = model.linked_scalar_publications = Publications(model)
    publication = registry.values.get(name)
    function = registry.functions.get(id(plan.node))
    if publication is not None and function is not None:
        owner, index, integer = publication
        if owner == function[0] and index < function[1]:
            return integer
    return None
