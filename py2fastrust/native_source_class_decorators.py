"""Original module-level class decorators with a stable native class layout."""
import ast

from .call_semantics import Argument, CallArguments
from .native_module_calls import BuiltinRef
from .native_source_decorators import Decoration


TOTAL_ORDERING = BuiltinRef('functools', 'total_ordering')
ORDER_SLOTS = frozenset({'__lt__', '__le__', '__gt__', '__ge__'})
# For a bool root result, use these Python short-circuit expressions.
ORDER_RECIPES = {
    '__lt__': {'__le__': ('or', ast.Eq), '__gt__': ('not_and', ast.NotEq), '__ge__': ('not', None)},
    '__le__': {'__lt__': ('and', ast.NotEq), '__gt__': ('not', None), '__ge__': ('not_or', ast.Eq)},
    '__gt__': {'__lt__': ('not_and', ast.NotEq), '__le__': ('not', None), '__ge__': ('or', ast.Eq)},
    '__ge__': {'__lt__': ('not', None), '__le__': ('not_or', ast.Eq), '__gt__': ('and', ast.NotEq)},
}


def dataclass_candidate(model, owner):
    # Dataclass fields must be available before method layouts are planned.
    # Preserve the established dataclass candidate in programs that import it
    # unless the spelling is an ordinary decorator defined in this module.
    decorators = owner.node.decorator_list
    if len(decorators) != 1 or 'dataclasses' not in model.module_linker.modules:
        return False
    from .native_dataclasses import decorator_shape
    decorator = decorators[0]
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    source = model.unit.original_unit(owner.node)
    if isinstance(target, ast.Name):
        if any(isinstance(statement, ast.FunctionDef) and statement.name == target.id for statement in source.tree.body):
            return False
        if any(isinstance(statement, ast.ImportFrom) and statement.module == 'functools'
               and any((alias.asname or alias.name) == target.id and alias.name == 'total_ordering' for alias in statement.names)
               for statement in source.tree.body):
            return False
    if isinstance(target, ast.Attribute) and target.attr == 'total_ordering':
        if isinstance(target.value, ast.Name) and any(
                isinstance(statement, ast.Import)
                and any(alias.name == 'functools' and (alias.asname or alias.name) == target.value.id for alias in statement.names)
                for statement in source.tree.body):
            return False
    return decorator_shape(decorator)


def prepare(model, plan, owner, environment):
    from .native_abrupt_values import empty, mark
    from .native_classes import ClassUnsupported, shape
    from .native_guard_flow import AnalysisPending

    node = owner.node
    record = Decoration()
    model.__dict__.setdefault('source_class_decorator_sites', {})[(plan.index, id(node))] = record
    owner.total_ordering_root = None
    for expression in node.decorator_list:
        value = model.expression(plan, expression, environment)
        record.expressions.append((expression, value))
        if empty(value):
            record.abrupt = True
            mark(model)
            break
        kind = shape(value)
        if kind is None and not model.final:
            raise AnalysisPending()
        if getattr(kind, 'targets', ()) == (TOTAL_ORDERING,):
            if len(node.decorator_list) != 1 or owner.base is not None or owner.subclassed:
                raise ClassUnsupported(expression, 'functools.total_ordering currently requires a single decorator on an ordinary class without source inheritance',
                                       proof='stable generated ordering slots')
            scope = model.unit.scope_for(node).ordinal
            if any(binding.owner == scope and binding.role == 'delete' and binding.name in ORDER_SLOTS
                   for binding in model.unit.bindings):
                raise ClassUnsupported(expression, 'functools.total_ordering needs the ordering methods present after the class body; deleting an ordering slot is not implemented',
                                       proof='stable generated ordering slots')
            owner.total_ordering_root = max(ORDER_SLOTS.intersection(owner.methods), default='')
    return record


def apply(model, plan, owner, record, environment):
    from .native_abrupt_values import empty, mark
    from .native_aot_callables import analyze_values
    from .native_classes import Cell, ClassUnsupported, shape
    from .native_guard_flow import AnalysisPending
    from .native_module_linking import ClassReferenceType

    node = owner.node
    kind = ClassReferenceType(owner.index)
    value = Cell(kind)
    for index, (expression, decorator) in reversed(list(enumerate(record.expressions))):
        if owner.total_ordering_root is not None:
            if not owner.total_ordering_root:
                model.exceptions.require(expression)
                record.abrupt = True
                mark(model)
            return
        arguments = CallArguments((Argument(node),), ())
        call = analyze_values(model.callable_cells, plan, expression, decorator, arguments, [value], [],
                              environment, identity=('source_class_decorator', id(node), index))
        record.applications.append((index, expression, call))
        value = call.result
        if empty(value):
            record.abrupt = True
            mark(model)
            return
        actual = shape(value)
        if actual is None and not model.final:
            raise AnalysisPending()
        if actual != kind:
            raise ClassUnsupported(expression, 'this class decorator can replace the class with a different dynamic value; returning the original native class kind is implemented',
                                   types=(('decorator result', actual),), proof='stable decorated class layout')


def site(emitter, node):
    return getattr(emitter.model, 'source_class_decorator_sites', {}).get((emitter.plan.index, id(node)))


def emit_application(emitter, node, owner, record, decorators, value):
    from .native_aot_callables import emit_values
    from .native_classes import Expression, shape
    from .native_module_linking import ClassReferenceType

    result = Expression(value, ClassReferenceType(owner.index))
    code = ''
    if owner.total_ordering_root == '':
        import dis
        import functools
        from .native import _string
        function = functools.total_ordering.__code__
        line = next(instruction.positions.lineno for instruction in dis.get_instructions(function)
                    if instruction.opname == 'RAISE_VARARGS')
        failure = emitter.fresh()
        decorator = record.expressions[0][0]
        error = '"ValueError: must define at least one ordering operation: < > <= >=".to_owned()'
        code = (f'let mut {failure}=native_at::<()>(Err({error}),{line},'
                f'({_string(function.co_filename)},"total_ordering")).unwrap_err();'
                f'{failure}.frames.push(({decorator.lineno},{emitter.location_code()}));'
                f'Err::<(),NativeError>({failure})?;')
        return code, result
    for index, expression, call in record.applications:
        before, result = emitter.capture(emit_values(emitter, expression, call, decorators[index], [result], [], shape(call.result)))
        code += before
    return code, result
