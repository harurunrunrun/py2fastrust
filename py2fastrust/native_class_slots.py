"""Literal ``__slots__`` declarations in static single-inheritance hierarchies.

``__slots__`` replaces the instance ``__dict__`` by one descriptor per listed
name. Instances can then hold only those attributes; a slot that was never
assigned reads as AttributeError like any missing attribute. The native frame
already stores instance attributes as fixed fields, so a declaration is
accepted when every attribute the program writes on instances is a declared
slot. Direct assignment to a missing attribute raises AttributeError. Class
attributes that conflict with a slot, non-literal declarations, private slots,
``__dict__``/``__weakref__`` entries and duplicate inherited slot descriptors
remain positioned diagnostics. An ordinary ancestor retains its instance
dictionary for all subclasses. ``__slots__`` itself is not readable.
"""
import ast


def _statement(owner, target):
    for statement in owner.body:
        if isinstance(statement, ast.Assign) and any(item is target for item in statement.targets):
            return statement
        if isinstance(statement, ast.AnnAssign) and statement.target is target:
            return statement
    return None


def _names(value):
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return (value.value,)
    if isinstance(value, (ast.Tuple, ast.List)) and all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in value.elts):
        return tuple(item.value for item in value.elts)
    return None


def _defined_names(model, owner):
    scope = model.unit.scope_for(owner.node).ordinal
    names = {model.display_name(binding.name) for binding in model.unit.bindings
             if binding.owner == scope and binding.role == 'import'}
    for statement in owner.node.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(statement.name)
        elif isinstance(statement, ast.Assign):
            names.update(item.id for item in statement.targets if isinstance(item, ast.Name))
        elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name) and statement.value is not None:
            names.add(statement.target.id)
    return names


def check_inherited_namespace(model, owner):
    from .native_class_inheritance import _ancestors
    from .native_classes import ClassUnsupported

    slots = getattr(model, 'class_slots', {})
    if not slots:
        return
    defined = _defined_names(model, owner)
    for ancestor in _ancestors(owner):
        hidden = slots.get(ancestor.node, frozenset()) & defined
        if hidden:
            raise ClassUnsupported(owner.node, f'class binding {min(hidden)!r} hides an inherited slot descriptor; instance lookup across such shadowing is not implemented',
                                   proof='inherited slot descriptor lookup')


def check_class_access(model, owner, name, node):
    from .native_class_inheritance import _ancestors
    from .native_classes import ClassUnsupported

    slots = getattr(model, 'class_slots', {})
    if slots and any(name in slots.get(definition.node, ()) for definition in (owner, *_ancestors(owner))):
        raise ClassUnsupported(node, f'class-side access to {name!r} needs its member descriptor; direct access to slot descriptor objects is not implemented',
                               proof='class slot descriptor objects')


def declare(model, owner, target):
    """Record the slots of ``owner`` for a ``__slots__ = ...`` class-body store; False if not applicable."""
    from .native_classes import ClassUnsupported
    node = getattr(owner, 'node', None)
    if not isinstance(node, ast.ClassDef):
        return False
    statement = _statement(node, target)
    names = _names(statement.value) if statement is not None and statement.value is not None else None
    if names is None or (isinstance(statement, ast.Assign) and len(statement.targets) != 1):
        raise ClassUnsupported(target, '__slots__ must be a literal string or tuple/list of strings for the native slot layout; computed declarations need the type_new slot protocol',
                               proof='literal __slots__ declaration')
    if node.keywords or (node.bases and owner.base is None):
        raise ClassUnsupported(target, '__slots__ needs a statically known single-inheritance layout; metaclasses and special base layouts are not implemented', proof='static __slots__ layout')
    if len(set(names)) != len(names) or any(not name.isidentifier() or name in {'__dict__', '__weakref__'} or name.startswith('__') and not name.endswith('__')
                                            for name in names):
        raise ClassUnsupported(target, 'these __slots__ entries need duplicate, private-name mangling or __dict__/__weakref__ slot handling, which is not implemented',
                               proof='plain __slots__ names')
    conflict = sorted(_defined_names(model, owner).intersection(names))
    if conflict:
        raise ClassUnsupported(target, f'{conflict[0]!r} in __slots__ conflicts with class variable; class creation raises ValueError, and that path is not implemented',
                               proof='__slots__ class variable conflict')
    slots = getattr(model, 'class_slots', None)
    if slots is None:
        slots = model.class_slots = {}
    from .native_class_inheritance import _ancestors
    declared = frozenset(names)
    for ancestor in _ancestors(owner):
        duplicates = declared.intersection(slots.get(ancestor.node, ()))
        if duplicates:
            raise ClassUnsupported(target, f'__slots__ entry {min(duplicates)!r} needs separate descriptors for the base and subclass; duplicate inherited slots are not implemented',
                                   proof='slot descriptor layout identity')
    slots[node] = declared
    return True


def missing_slot(model, owner, name):
    from .native_class_inheritance import _ancestors
    slots = getattr(model, 'class_slots', {})
    for definition in (owner, *_ancestors(owner)):
        declared = slots.get(definition.node)
        if declared is None or name in declared:
            return False
    return True


def check_write(model, owner, name, node):
    if missing_slot(model, owner, name):
        from .native_classes import ClassUnsupported
        raise ClassUnsupported(node, f'assigning attribute {name!r} outside __slots__ needs a proved descriptor or a missing-slot error for this store form',
                               proof='__slots__ attribute layout')


def analyze_missing_store(model, plan, node, owner, name):
    sites = model.__dict__.setdefault('missing_slot_stores', {})
    key = plan.index, id(node)
    sites.pop(key, None)
    parent = model.generators.parents.get(id(node))
    direct = (isinstance(parent, ast.Assign) and len(parent.targets) == 1 and parent.targets[0] is node
              or isinstance(parent, ast.AnnAssign) and parent.target is node)
    if not direct or not missing_slot(model, owner, name):
        return False
    namespaces = getattr(model, 'class_namespaces', None)
    if namespaces is not None and any(namespaces.lookup(owner, member) is not None
                                      for member in (name, '__setattr__')):
        return False
    if name.startswith('__') and name.endswith('__'):
        return False
    model.exceptions.require(node)
    typename = owner.node.name.encode('utf-8')[:100].decode('utf-8', errors='ignore')
    sites[key] = (f"AttributeError: '{typename}' object has no attribute '{name}' "
                  'and no __dict__ for setting new attributes')
    return True


def failed_store(model, plan, target):
    return getattr(model, 'missing_slot_stores', {}).get((plan.index, id(target)))


def emit_missing_store(emitter, node, value):
    from .native import _string

    message = failed_store(emitter.model, emitter.plan, node)
    if message is None:
        return None
    owner = emitter.expression(node.value)
    failure = emitter.at(f'Err::<(),String>({_string(message)}.to_owned())', node)
    return f'let _={value.code};let _={owner.code};{failure};'
