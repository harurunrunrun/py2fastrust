"""Typed, single-inheritance ABC declarations and ordinary abstract methods."""

import ast

from .native_module_calls import BuiltinRef


class AbcAdapter:
    NAMES = frozenset({'ABC', 'abstractmethod'})
    TYPES = frozenset({'ABC'})

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported
        raise ClassUnsupported(node, f'abc.{identity.name} is supported in typed class declarations; '
                               'calling it as a value needs the ABC metaclass and mutable function metadata',
                               proof='canonical source ABC declaration')


def _stable_import(model, unit, declaration, expression, member):
    from .native_class_inheritance import _rebound
    from .native_classes import ClassUnsupported

    module = model.module_linker.modules.get('abc')
    if module is None or not module.native_adapter:
        return False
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
            if binding.name != key or binding.module != 'abc':
                continue
            if isinstance(expression, ast.Attribute):
                matches = binding.exported_name is None and expression.attr == member
            else:
                matches = binding.exported_name == member
            if not matches:
                return False
            if _rebound(model, unit, key, binding.node):
                raise ClassUnsupported(expression, f'abc.{member} needs a stable import binding at the class definition',
                                       proof='canonical ABC declaration object')
            return True
    return False


def root(model, unit, node):
    return (len(node.bases) == 1 and not node.keywords
            and _stable_import(model, unit, node, node.bases[0], 'ABC'))


def plan(model, unit, owner):
    from .native_classes import ClassUnsupported

    if not owner.abc_root and (owner.base is None or not owner.base.abc_hierarchy):
        return
    owner.abc_hierarchy = True
    node = owner.node
    if node.decorator_list:
        raise ClassUnsupported(node.decorator_list[0], 'decorating a source ABC can replace its computed abstract-method set',
                               proof='statically known ABC namespace')
    unresolved = set() if owner.base is None else set(owner.base.abstract_methods)
    inherited = set(unresolved)
    for statement in node.body:
        if isinstance(statement, ast.FunctionDef):
            canonical = [item for item in statement.decorator_list
                         if _stable_import(model, unit, node, item, 'abstractmethod')]
            name = model.unit.name_for(statement)
            if canonical:
                if len(statement.decorator_list) != 1:
                    raise ClassUnsupported(canonical[0], 'stacked abstractmethod decorators require abstract metadata on the composed descriptor',
                                           proof='ABC descriptor abstractness')
                owner.abstract_definitions.add(statement)
                unresolved.add(name)
            else:
                unresolved.discard(name)
        elif (isinstance(statement, ast.Pass)
              or isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)
              or isinstance(statement, ast.AnnAssign) and statement.value is None):
            continue
        else:
            raise ClassUnsupported(statement, 'ABC class-body publication of arbitrary values needs __isabstractmethod__ lookup on those objects',
                                   proof='statically known ABC namespace')
    owner.abstract_methods = tuple(sorted(unresolved))
    owner.abc_guarded_members = inherited | unresolved


def verify(model, caller, node, environment, name):
    """Evaluate the original base/decorator and verify canonical callable identity."""
    from .native_aot_callables import function_kind
    from .native_classes import ClassUnsupported, shape
    from .native_guard_flow import AnalysisPending

    kind = shape(model.expression(caller, node, environment))
    if kind is None and not model.final:
        raise AnalysisPending()
    if not function_kind(kind) or kind.targets != (BuiltinRef('abc', name),):
        raise ClassUnsupported(node, f'this expression is not proved to be the canonical abc.{name}',
                               types=(('expression', kind),), proof='canonical ABC declaration object')


def guard_write(owner, name, node):
    from .native_classes import ClassUnsupported

    if name in owner.abc_guarded_members:
        raise ClassUnsupported(node, f'mutating ABC method {name!r} needs runtime recomputation of inherited abstractness at subclass publication',
                               proof='stable ABC method namespace')


def construction_error(owner):
    if not owner.abstract_methods:
        return None
    names = ', '.join(repr(name) for name in owner.abstract_methods)
    methods = 'method' if len(owner.abstract_methods) == 1 else 'methods'
    return f"TypeError: Can't instantiate abstract class {owner.node.name} without an implementation for abstract {methods} {names}"
