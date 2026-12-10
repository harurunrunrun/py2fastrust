"""Static typing.TypedDict declarations whose constructors allocate builtin dictionaries."""
import ast

from .native_module_calls import BuiltinRef


IDENTITY = BuiltinRef('typing', 'TypedDict')


def root(model, unit, declaration):
    """Recognize an earlier canonical import, then verify its live value at publication."""
    if len(declaration.bases) != 1:
        return False
    module = model.module_linker.modules.get('typing')
    if module is None or not module.native_adapter:
        return False
    expression = declaration.bases[0]
    qualifier = expression.value if isinstance(expression, ast.Attribute) else expression
    if not isinstance(qualifier, ast.Name):
        return False
    key = model.unit.resolved_names.get(id(qualifier))
    for statement in unit.tree.body:
        if statement is declaration:
            break
        if not isinstance(statement, (ast.Import, ast.ImportFrom)):
            continue
        for binding in model.unit.import_bindings(statement):
            if binding.name != key or binding.module != 'typing':
                continue
            if isinstance(expression, ast.Attribute):
                return binding.exported_name is None and expression.attr == 'TypedDict'
            return binding.exported_name == 'TypedDict'
    return False


def plan(owner):
    from .native_classes import ClassUnsupported
    node = owner.node
    if node.decorator_list:
        raise ClassUnsupported(node.decorator_list[0], 'a decorator can replace this TypedDict class with a different callable',
                               proof='canonical TypedDict constructor identity')
    if (len(node.keywords) > 1 or any(keyword.arg != 'total' or not isinstance(keyword.value, ast.Constant)
                                     or type(keyword.value.value) is not bool for keyword in node.keywords)):
        raise ClassUnsupported(node, 'TypedDict class keywords require a literal boolean total option',
                               proof='native TypedDict class declaration')
    for member in node.body:
        if isinstance(member, ast.Pass) or (isinstance(member, ast.Expr)
                and isinstance(member.value, ast.Constant)
                and (member.value.value is Ellipsis or isinstance(member.value.value, str))):
            continue
        if (isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name)
                and member.simple and member.value is None):
            continue
        raise ClassUnsupported(member, 'TypedDict supports annotation-only fields; executable class attributes and methods need its metaclass namespace protocol',
                               proof='native TypedDict field declaration')


def prepare(model, caller, owner, environment):
    from .native_classes import ClassUnsupported, shape
    from .native_guard_flow import AnalysisPending
    from .native_module_linking import ClassReferenceType
    base = owner.node.bases[0]
    kind = shape(model.expression(caller, base, environment))
    if kind is None and not model.final:
        raise AnalysisPending()
    valid = (kind == ClassReferenceType(owner.base.index) if owner.base is not None
             else getattr(kind, '_native_function_reference', False) and kind.targets == (IDENTITY,))
    if not valid:
        raise ClassUnsupported(base, 'this base expression is not the proved canonical TypedDict factory or retained TypedDict class',
                               types=(('base', kind),), proof='native TypedDict definition binding')
    for field in owner.node.body:
        if isinstance(field, ast.AnnAssign) and not _annotation(model, caller, field.annotation, environment):
            raise ClassUnsupported(field.annotation, 'this TypedDict annotation can need runtime evaluation by the typing metaclass; only proved plain type expressions are implemented',
                                   proof='TypedDict annotation evaluation without skipped effects')


def _annotation(model, caller, node, environment):
    from .native_classes import shape
    from .native_module_linking import ClassReferenceType
    from .native_named_tuples import _plain_type_expression
    from .native_typing_aliases import AnnotationAlias
    if isinstance(node, ast.Constant):
        if node.value is None:
            return True
        if not isinstance(node.value, str):
            return False
        try:
            ast.parse(node.value, mode='eval')
        except SyntaxError:
            return False
        return True
    if _plain_type_expression(model, caller, node, environment):
        return True
    if isinstance(node, ast.Name):
        known = model.module_linker.pure_cell(caller, node, environment)
        return known is not None and isinstance(shape(known), ClassReferenceType)
    if isinstance(node, ast.Subscript) and isinstance(node.value, (ast.Name, ast.Attribute)):
        known = model.module_linker.pure_cell(caller, node.value, environment)
        kind = shape(known) if known is not None else None
        return (isinstance(kind, AnnotationAlias) and kind.name in {'Required', 'NotRequired', 'ReadOnly'}
                and not isinstance(node.slice, (ast.Tuple, ast.Slice))
                and _annotation(model, caller, node.slice, environment))
    return False


def class_owner(model, kind):
    from .native_module_linking import ClassReferenceType
    if isinstance(kind, ClassReferenceType):
        owner = model.class_namespaces.owners[kind.definition]
        if owner.typed_dict:
            return owner
    return None


def guard_attribute(model, node, kind):
    from .native_classes import ClassUnsupported
    from .native_types import alternatives
    if node.attr in {'__name__', '__qualname__', '__module__', '__doc__'} and isinstance(node.ctx, ast.Load):
        return
    if any(class_owner(model, part) is not None for part in alternatives(kind)):
        raise ClassUnsupported(node, f'TypedDict class attribute {node.attr!r} needs its metaclass metadata or mutation protocol',
                               proof='runtime TypedDict class namespace')
