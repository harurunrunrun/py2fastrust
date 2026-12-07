"""Builtins and members implemented only on the typed class-frame path.

A program that reads one of these names or calls one of these members is
lowered with class frames; the scalar path has no adapter for them.
"""
import ast

NAMES = {'frozenset': 'frozenset values', 'complex': 'complex values', 'slice': 'slice objects', 'hash': 'builtin hash', 'sumprod': 'math.sumprod', 'isclose': 'math.isclose'}
MEMBERS = {'to_bytes': 'int byte conversion', 'from_bytes': 'int byte conversion', 'hex': 'float and bytes hex text',
           'conjugate': 'complex values', 'sumprod': 'math.sumprod', 'isclose': 'math.isclose',
           'is_integer': 'numeric is_integer', 'as_integer_ratio': 'numeric integer ratios',
           'maketrans': 'text translation tables', 'translate': 'text translation tables',
           'fromhex': 'bytes from hex text', 'expandtabs': 'str.expandtabs'}


def _view_names(unit):
    views = set()
    for node in ast.walk(unit.tree):
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr in ('keys', 'values', 'items') and not node.value.args):
            views.update(target.id for target in node.targets if isinstance(target, ast.Name))
    return views


def required(unit):
    views = None
    for node in ast.walk(unit.tree):
        # Membership in a dictionary view is lowered by the class mapping views.
        if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
            if views is None:views = _view_names(unit)
            for right in node.comparators:
                if (isinstance(right, ast.Name) and right.id in views or isinstance(right, ast.Call) and isinstance(right.func, ast.Attribute)
                        and right.func.attr in ('keys', 'values', 'items') and not right.args):
                    return 'dictionary view membership'
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in NAMES:return NAMES[node.id]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in MEMBERS:
            return MEMBERS[node.func.attr]
        # Several set-difference operands are lowered only by the CPython set tables.
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in ('difference', 'difference_update') and len(node.args) != 1):
            return 'set difference operands'
    return None


def _float_keys(unit, analysis):
    """Ordering calls whose key lambda returns floats use the framed float orderings."""
    from .native_types import alternatives
    lambdas = []
    for node in ast.walk(unit.tree):
        if not isinstance(node, ast.Call):continue
        named = isinstance(node.func, ast.Name) and node.func.id in ('sorted', 'min', 'max')
        method = isinstance(node.func, ast.Attribute) and node.func.attr == 'sort'
        if not (named or method):continue
        lambdas.extend(keyword.value.body for keyword in node.keywords if keyword.arg == 'key' and isinstance(keyword.value, ast.Lambda))
    for body in lambdas:
        for child in ast.walk(body):
            if (isinstance(child, ast.Constant) and type(child.value) is float or isinstance(child, ast.BinOp) and isinstance(child.op, ast.Div)
                    or isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id == 'float'):
                return True
    for facts in analysis.scopes.values():
        for body in lambdas:
            try:kind = facts.expressions.get(unit.ordinal(body))
            except KeyError:continue
            if kind is not None and 'float' in alternatives(kind):return True
    return False


def requires_frames(unit, analysis):
    """`int in bytes` (bytes_contains with a byte value) is lowered on class frames."""
    if _float_keys(unit, analysis):return True
    nodes = [node for node in ast.walk(unit.tree) if isinstance(node, ast.Compare)
             and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops)]
    if not nodes:return False
    for facts in analysis.scopes.values():
        for node in nodes:
            values = [node.left, *node.comparators]
            for index, op in enumerate(node.ops):
                if not isinstance(op, (ast.In, ast.NotIn)):continue
                try:
                    left = facts.expressions.get(unit.ordinal(values[index]))
                    right = facts.expressions.get(unit.ordinal(values[index + 1]))
                except KeyError:
                    continue
                if right == 'bytes' and left in ('int', 'bool'):return True
    return False
