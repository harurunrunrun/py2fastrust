"""Builtins and members implemented only on the typed class-frame path.

A program that reads one of these names or calls one of these members is
lowered with class frames; the scalar path has no adapter for them.
"""
import ast

NAMES = {'frozenset': 'frozenset values', 'complex': 'complex values', 'slice': 'slice objects', 'hash': 'builtin hash', 'callable': 'builtin callable', 'sumprod': 'math.sumprod', 'isclose': 'math.isclose', 'fma': 'math.fma', 'frexp': 'math.frexp', 'ldexp': 'math.ldexp', 'modf': 'math.modf', 'gamma': 'math.gamma', 'lgamma': 'math.lgamma'}
MEMBERS = {'to_bytes': 'int byte conversion', 'from_bytes': 'int byte conversion', 'hex': 'float and bytes hex text',
           'conjugate': 'complex values', 'sumprod': 'math.sumprod', 'isclose': 'math.isclose',
           'fma': 'math.fma', 'frexp': 'math.frexp', 'ldexp': 'math.ldexp', 'modf': 'math.modf', 'gamma': 'math.gamma', 'lgamma': 'math.lgamma',
           'is_integer': 'numeric is_integer', 'as_integer_ratio': 'numeric integer ratios',
           'maketrans': 'text translation tables', 'translate': 'text translation tables',
           'fromhex': 'float and bytes from hex text', 'expandtabs': 'str.expandtabs',
           'from_number': 'numeric-only constructors'}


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
        if isinstance(node, ast.TemplateStr):return 'template strings'
        if isinstance(node,ast.Dict) and any(key is None for key in node.keys):return 'dictionary display expansion'
        if isinstance(node, ast.comprehension) and any(
                isinstance(target, (ast.Attribute, ast.Subscript)) and isinstance(target.ctx, ast.Store)
                for target in ast.walk(node.target)):
            return 'indexed or attribute comprehension targets'
        # Membership in a dictionary view is lowered by the class mapping views.
        if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
            if views is None:views = _view_names(unit)
            for right in node.comparators:
                if (isinstance(right, ast.Name) and right.id in views or isinstance(right, ast.Call) and isinstance(right.func, ast.Attribute)
                        and right.func.attr in ('keys', 'values', 'items') and not right.args):
                    return 'dictionary view membership'
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in NAMES:return NAMES[node.id]
        if isinstance(node,ast.Attribute) and isinstance(node.ctx,ast.Load) and node.attr=='__round__':return 'numeric round descriptors'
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
    if _optional_slice_bounds(unit, analysis):return True
    if _dict_equality(unit, analysis):return True
    if _list_comparison(unit, analysis):return True
    if _numeric_union_unary(unit, analysis):return True
    if _print_keyword_values(unit):return True
    if _sequence_bisect(unit, analysis):return True
    if _float_list_search(unit, analysis):return True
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


def _optional_slice_bounds(unit, analysis):
    """Slice bounds that may be an integer or None are converted per value on class frames."""
    from .native_types import alternatives
    parts = [part for node in ast.walk(unit.tree) if isinstance(node, ast.Slice)
             for part in (node.lower, node.upper, node.step) if part is not None]
    if not parts:return False
    for facts in analysis.scopes.values():
        for part in parts:
            try:
                kind = facts.expressions.get(unit.ordinal(part))
            except KeyError:
                continue
            kinds = alternatives(kind) if kind is not None else ()
            if kinds and 'none' in kinds and len(kinds) > 1:return True
    return False


def _dict_equality(unit, analysis):
    """== / != between dictionaries is lowered by the class-frame dict_equal adapter."""
    from .native_key_types import DictType
    from .native_types import alternatives
    nodes = [node for node in ast.walk(unit.tree) if isinstance(node, ast.Compare)
             and any(isinstance(op, (ast.Eq, ast.NotEq)) for op in node.ops)]
    if not nodes:return False
    for facts in analysis.scopes.values():
        for node in nodes:
            for operand in (node.left, *node.comparators):
                try:kind = facts.expressions.get(unit.ordinal(operand))
                except KeyError:continue
                if kind is not None and any(isinstance(choice, DictType) for choice in alternatives(kind)):return True
    return False


def _list_comparison(unit, analysis):
    """Rich comparisons between lists are lowered by the class-frame sequence comparator."""
    from .native_types import ListType, alternatives
    operators = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)
    nodes = [node for node in ast.walk(unit.tree) if isinstance(node, ast.Compare) and any(isinstance(op, operators) for op in node.ops)]
    if not nodes:return False
    def listed(kind):
        return kind is not None and all(isinstance(choice, ListType) or choice == 'list_int' for choice in alternatives(kind))
    for facts in analysis.scopes.values():
        for node in nodes:
            values = [node.left, *node.comparators]
            for index, op in enumerate(node.ops):
                if not isinstance(op, operators):continue
                try:
                    left = facts.expressions.get(unit.ordinal(values[index]))
                    right = facts.expressions.get(unit.ordinal(values[index + 1]))
                except KeyError:
                    continue
                if listed(left) and listed(right):return True
    return False


def _numeric_union_unary(unit, analysis):
    """Unary +/- on an int-or-float union is applied per alternative on class frames."""
    from .native_types import alternatives
    nodes = [node for node in ast.walk(unit.tree) if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub))]
    if not nodes:return False
    for facts in analysis.scopes.values():
        for node in nodes:
            try:kind = facts.expressions.get(unit.ordinal(node.operand))
            except KeyError:continue
            kinds = alternatives(kind) if kind is not None else ()
            if len(kinds) > 1 and 'float' in kinds:return True
    return False


def _print_keyword_values(unit):
    """print keywords beyond literal sep/end text, literal bool flush and sys stream files use class frames."""
    for node in ast.walk(unit.tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'print'):continue
        for keyword in node.keywords:
            value = keyword.value
            if keyword.arg in ('sep', 'end') and isinstance(value, ast.Constant) and type(value.value) is str:continue
            if keyword.arg == 'flush' and isinstance(value, ast.Constant) and type(value.value) is bool:continue
            if keyword.arg == 'file' and isinstance(value, ast.Attribute):continue
            return True
    return False


def _sequence_bisect(unit, analysis):
    """bisect searches over tuples, str and bytes are lowered by the class-frame bisect adapter."""
    from .native_types import TupleType, TupleSequenceType, alternatives
    names = {'bisect', 'bisect_left', 'bisect_right'}
    calls = [node for node in ast.walk(unit.tree) if isinstance(node, ast.Call) and node.args
             and (isinstance(node.func, ast.Name) and node.func.id in names or isinstance(node.func, ast.Attribute) and node.func.attr in names)]
    if not calls:return False
    for facts in analysis.scopes.values():
        for node in calls:
            try:kind = facts.expressions.get(unit.ordinal(node.args[0]))
            except KeyError:continue
            if kind is not None and any(choice in ('str', 'bytes') or isinstance(choice, (TupleType, TupleSequenceType)) for choice in alternatives(kind)):
                return True
    return False


def _float_list_search(unit, analysis):
    """list.count/index/remove over float elements need identity-first equality (class frames)."""
    from .native_types import ListType, alternatives
    calls = [node for node in ast.walk(unit.tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr in ('count', 'index', 'remove')]
    if not calls:return False
    for facts in analysis.scopes.values():
        for node in calls:
            try:kind = facts.expressions.get(unit.ordinal(node.func.value))
            except KeyError:continue
            for choice in alternatives(kind) if kind is not None else ():
                if isinstance(choice, ListType) and 'float' in alternatives(choice.element):return True
    return False
