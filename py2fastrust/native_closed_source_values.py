"""Derive a closed value from original source without executing submitted code."""
import ast
from dataclasses import dataclass

from .call_semantics import CallBindingError, normalize_call
from .native_annotations import future_directive


class Unproved(ValueError):
    """The source value depends on operations outside the closed proof."""


@dataclass
class Definition:
    node: ast.FunctionDef
    defaults: dict


def literal(node):
    # literal_eval accepts set() syntactically, even when that name is rebound.
    if any(isinstance(child, ast.Call) for child in ast.walk(node)):
        raise Unproved('the initializer can invoke a callable')
    try:
        return ast.literal_eval(node)
    except (TypeError, ValueError, SyntaxError):
        raise Unproved('the initializer can execute a nonliteral operation') from None


def immutable(value):
    if type(value) is tuple:
        return all(immutable(item) for item in value)
    if type(value) is int:
        return -(1 << 63) <= value < 1 << 63
    return type(value) in {str, bytes, bool, float, complex, type(None)}


def assignment(statement):
    if isinstance(statement, ast.Assign):
        return statement.targets, statement.value
    if isinstance(statement, ast.AnnAssign):
        return (statement.target,), statement.value
    return (), None


class ClosedValue:
    def __init__(self, unit, boundary):
        self.unit = unit
        self.rows = {binding.node: binding for binding in unit.bindings}
        self.values = {}
        self.functions = {}
        self.active = set()
        for statement in unit.tree.body:
            if statement is boundary:
                break
            self.prepare(statement)

    def binding(self, node):
        return self.rows[self.unit.ordinal(node)]

    def prepare(self, statement):
        """Read declarations in the order in which the module publishes them."""
        if (isinstance(statement, ast.Pass) or future_directive(statement)
                or isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)):
            return
        if isinstance(statement, ast.FunctionDef) and not (statement.decorator_list or statement.type_params):
            signature = self.unit.signature_for(statement)
            defaults = {slot.name: literal(slot.expression) for slot in signature.defaults}
            name = self.binding(statement).name
            self.values.pop(name, None)
            self.functions[name] = Definition(statement, defaults)
            return
        targets, expression = assignment(statement)
        if targets and all(isinstance(target, ast.Name) for target in targets):
            if expression is None:
                return
            value = literal(expression)
            for target in targets:
                name = self.binding(target).name
                self.functions.pop(name, None)
                self.values.pop(name, None)
                if immutable(value):
                    self.values[name] = value
            return
        raise Unproved('an earlier module statement can change the helper bindings at runtime')

    def expression(self, node, scope, local):
        if isinstance(node, ast.Name):
            row = self.binding(node)
            table = local if row.owner == scope and not self.unit.is_module_scope(scope) else self.values
            if ((row.owner == scope or self.unit.is_module_scope(row.owner)) and row.name in table):
                return table[row.name]
            raise Unproved(f'value of {node.id!r} is runtime-dependent or aliases mutable module storage')
        if isinstance(node, (ast.Tuple, ast.List)):
            values = [self.expression(item, scope, local) for item in node.elts]
            return tuple(values) if isinstance(node, ast.Tuple) else values
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = self.expression(node.left, scope, local)
            right = self.expression(node.right, scope, local)
            if type(left) is type(right) and type(left) in {str, bytes, tuple, list}:
                return left + right
            raise Unproved('addition requires proved matching sequence types')
        if isinstance(node, ast.IfExp):
            branch = node.body if self.expression(node.test, scope, local) else node.orelse
            return self.expression(branch, scope, local)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            row = self.binding(node.func)
            if self.unit.is_module_scope(row.owner) and row.name in self.functions:
                return self.call(node, self.functions[row.name], scope, local)
            raise Unproved(f'call to {node.func.id!r} has no closed source definition')
        value = literal(node)
        if immutable(value):
            return value
        raise Unproved('the value is not a closed literal or a freshly constructed list or tuple')

    def call(self, site, definition, scope, local):
        node = definition.node
        if node in self.active:
            raise Unproved('a helper call is recursive')
        if any(isinstance(child, (ast.Yield, ast.YieldFrom)) for child in ast.walk(node)):
            raise Unproved('a helper constructs a generator')
        signature = self.unit.signature_for(node)
        try:
            arguments = signature.plan(normalize_call(site))
            defaults = {name: definition.defaults[name] for name in arguments.defaults}
            if not all(immutable(value) for value in defaults.values()):
                raise Unproved('a default argument aliases mutable function storage')
            bound = arguments.capture(lambda expr, _: self.expression(expr, scope, local), defaults=defaults)
        except CallBindingError as error:
            raise Unproved(str(error)) from None
        self.active.add(node)
        try:
            scope = self.unit.scope_for(node).ordinal
            _, value = self.block(node.body, scope, dict(bound.by_name))
            return value
        finally:
            self.active.remove(node)

    def block(self, statements, scope, local):
        for statement in statements:
            if isinstance(statement, ast.Return):
                return True, None if statement.value is None else self.expression(statement.value, scope, local)
            if isinstance(statement, ast.Pass) or (isinstance(statement, ast.Expr)
                                                   and isinstance(statement.value, ast.Constant)):
                continue
            if isinstance(statement, ast.If):
                branch = statement.body if self.expression(statement.test, scope, local) else statement.orelse
                returned, value = self.block(branch, scope, local)
                if returned:
                    return True, value
                continue
            targets, expression = assignment(statement)
            if expression is not None and targets and all(isinstance(target, ast.Name) for target in targets):
                value = self.expression(expression, scope, local)
                for target in targets:
                    binding = self.binding(target)
                    if binding.owner != scope:
                        raise Unproved(f'helper updates nonlocal storage {binding.name!r}')
                    local[binding.name] = value
                continue
            raise Unproved(f'helper statement {type(statement).__name__} can alter export data at runtime')
        return False, None


def derive(unit, statement, expression):
    # A direct module alias can expose the original export sequence to later writes.
    if isinstance(expression, ast.Name):
        raise Unproved('the export sequence aliases an existing module binding')
    scope = unit.nodes[unit.ordinal(statement)].scope
    return ClosedValue(unit, statement).expression(expression, scope, {})
