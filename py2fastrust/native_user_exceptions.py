"""Static source exception identities and ordinary initializer field layouts.

Empty-body classes add a name and a place in the exception hierarchy. An
original source initializer can also populate a typed backing layout, retained
by the shared exception payload. Exception identity, positional arguments,
display and traceback state use the existing exception representation.
"""
import ast

from .native_exception_values import ExceptionClass, PARENTS

BASES = frozenset({'Exception', 'LookupError', 'IndexError', 'ValueError', 'TypeError', 'RuntimeError', 'StopIteration'})


def _initializer(model, node):
    from .native_classes import ClassUnsupported
    members = [item for item in node.body if not isinstance(item, ast.Pass)
               and not (isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant)
                        and (type(item.value.value) is str or item.value.value is Ellipsis))]
    if not members:
        return None
    if (len(members) != 1 or not isinstance(members[0], ast.FunctionDef)
            or members[0].name != '__init__' or members[0].decorator_list or members[0].type_params):
        raise ClassUnsupported(node, 'source exception classes support one ordinary __init__ and plain instance fields; other methods and class members need exception object descriptor dispatch',
                               proof='source exception class instance layout')
    initializer = members[0]
    args = initializer.args.posonlyargs + initializer.args.args
    if not args:
        raise ClassUnsupported(initializer, 'source exception __init__ needs a positional receiver',
                               proof='source exception initializer receiver ownership')
    receiver = model.unit.name_for(args[0])
    parents = {id(child): parent for parent in ast.walk(initializer) for child in ast.iter_child_nodes(parent)}
    for item in ast.walk(initializer):
        if isinstance(item, (ast.Yield, ast.YieldFrom)):
            raise ClassUnsupported(item, 'source exception __init__ cannot suspend its instance construction',
                                   proof='synchronous source exception initialization')
        if not isinstance(item, ast.Name) or model.unit.name_for(item) != receiver:
            continue
        parent = parents[id(item)]
        if (not isinstance(item.ctx, ast.Load) or not isinstance(parent, ast.Attribute)
                or parent.attr in {'args', 'add_note', 'with_traceback', 'value'}
                or parent.attr.startswith('__') and parent.attr.endswith('__')):
            raise ClassUnsupported(item, 'source exception __init__ can use its receiver for ordinary fields; exception metadata and escaping the receiver need the complete exception object',
                                   proof='source exception initializer receiver ownership')
        if any(isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.GeneratorExp))
               for scope in _enclosing(parent, parents, initializer)):
            raise ClassUnsupported(item, 'a nested scope can retain the initializer receiver outside the exception construction',
                                   proof='source exception initializer receiver ownership')
    return initializer


def _enclosing(node, parents, boundary):
    node = parents.get(id(node))
    while node is not None and node is not boundary:
        yield node
        node = parents.get(id(node))


def _state_layout(model, unit, node, initializer):
    from .native_classes import ClassPlan, ClassUnsupported
    key = f'\0exception_state:{model.unit.ordinal(node)}'
    owner = ClassPlan(node, len(model.classes), source_unit=unit, module_name=unit.name, canonical_name=key)
    model.classes[key] = owner
    method = model.function(initializer, owner)
    if set(method.defaults) != set(method.default_literals):
        raise ClassUnsupported(initializer, 'source exception __init__ needs literal defaults until class-time exception method defaults can be captured',
                               proof='source exception initializer default publication')
    owner.methods['__init__'] = method
    parameters = initializer.args.posonlyargs + initializer.args.args
    receiver = model.unit.name_for(parameters[0])
    owner.exception_fields = {
        model.resolved_name(method, item) for item in ast.walk(initializer)
        if isinstance(item, ast.Attribute) and isinstance(item.ctx, ast.Store)
        and isinstance(item.value, ast.Name) and model.unit.name_for(item.value) == receiver
    }
    return owner


def discover(model, unit, node):
    """Register ``node`` as a source exception class when it qualifies; True when registered."""
    from .native_classes import ClassUnsupported
    if unit is not model.unit.main or len(node.bases) != 1 or node.keywords or node.decorator_list or getattr(node, 'type_params', ()):
        return False
    base = node.bases[0]
    if not isinstance(base, ast.Name):return False
    registry = model.__dict__.setdefault('user_exceptions', {})
    key = model.unit.resolved_names.get(id(base))
    parent = registry.get(key)
    if parent is None:
        if key not in PARENTS:return False
        if key not in BASES:
            raise ClassUnsupported(base, 'subclassing ' + key + ' needs its special runtime protocol (exception groups, iteration or interpreter control); Exception, LookupError, IndexError, ValueError, TypeError, RuntimeError and StopIteration subclasses are implemented',
                                   proof='source exception class base')
        parent = ExceptionClass(key)
    initializer = _initializer(model, node)
    import builtins
    if hasattr(builtins, node.name):
        raise ClassUnsupported(node, 'an exception class that reuses a builtin name would share its traceback and handler spelling; that name aliasing is not implemented',
                               proof='distinct source exception class name')
    name = model.definition_name(node)
    for other in ast.walk(unit.tree):
        if other is node:continue
        if (isinstance(other, ast.Name) and not isinstance(other.ctx, ast.Load)
                or isinstance(other, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.alias, ast.arg))):
            if model.unit.resolved_names.get(id(other)) == name:
                raise ClassUnsupported(other, 'this rebinds a source exception class name; a mutable exception-class binding is not implemented',
                                       proof='static source exception class binding')
    kind = registry[name] = ExceptionClass(node.name, parent, len(registry))
    layouts = model.__dict__.setdefault('user_exception_layouts', {})
    if initializer is not None:
        layouts[kind] = _state_layout(model, unit, node, initializer)
    elif parent in layouts:
        layouts[kind] = layouts[parent]
    model.__dict__.setdefault('user_exception_nodes', set()).add(id(node))
    return True


def state_layout(model, owner):
    return getattr(model, 'user_exception_layouts', {}).get(owner)


def is_definition(model, node):
    return isinstance(node, ast.ClassDef) and id(node) in getattr(model, 'user_exception_nodes', ())


def user_class(model, plan, node):
    registry = getattr(model, 'user_exceptions', None)
    if not registry:return None
    return registry.get(model.resolved_name(plan, node))


def covered(model, names):
    """Add the source exception classes whose ancestry reaches any name in ``names``."""
    result = set(names)

    adapters = getattr(getattr(model, 'callable_cells', None), 'member_adapters', {})
    loaded = getattr(getattr(model, 'unit', None), 'native_adapter_modules', ())
    for module in loaded:
        for name, base in getattr(adapters.get(module), 'EXCEPTION_BASES', {}).items():
            if base in names:
                result.add(name)
    for kind in getattr(model, 'user_exceptions', {}).values():
        ancestor = kind
        while ancestor is not None:
            if ancestor.name in names:
                result.add(kind.name)
                break
            ancestor = ancestor.parent
    return frozenset(result)
