"""Presence of the bindings installed by the CPython 3.14 module prologue."""
import __future__
import ast


NAMES = frozenset({'__annotate__', '__conditional_annotations__', '__annotations__'})


def presence(unit, *, inherited_flags=0):
    if unit is None:return frozenset()
    pending = list(unit.tree.body)
    has_annotations = False
    has_simple = False
    while pending:
        node = pending.pop()
        if isinstance(node, ast.AnnAssign):
            has_annotations = True
            has_simple |= bool(node.simple)
        elif not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            pending.extend(ast.iter_child_nodes(node))
    if not has_annotations:return frozenset()
    names = {'__conditional_annotations__'}
    if (unit.future_flags | inherited_flags) & __future__.annotations.compiler_flag:
        names.add('__annotations__')
    elif has_simple:
        names.add('__annotate__')
    return frozenset(names)


def exec_presence(model, unit):
    # Literal exec compiles in the original module's inherited future mode.
    return presence(unit, inherited_flags=model.unit.main.future_flags)


def initial(model, unit):
    if unit is None:return frozenset()
    cache = model.__dict__.setdefault('module_initial_annotation_presence', {})
    if unit.name not in cache:cache[unit.name] = presence(unit)
    return cache[unit.name]


def possible(model, module=None):
    """Metadata slots that a module or any of its literal exec bodies may install."""
    linker = getattr(model, 'module_linker', None)
    if linker is None:return initial(model, model.unit)
    cache = model.__dict__.setdefault('module_annotation_presence', {})
    if module.name not in cache:
        names = initial(model, module.source_unit)
        if module.name == model.unit.main.name:
            executed = set(model.unit.exec_units.values())
            names = names.union(*(exec_presence(model, unit) for unit in model.unit.source_units if unit.name in executed))
        cache[module.name] = names
    return cache[module.name]


def guard_bindings(model, nodes):
    """The presence bits carry no annotation object for typed access or mutation."""
    from .native_classes import ClassUnsupported

    linker = getattr(model, 'module_linker', None)
    for binding in model.iter_bindings():
        name = model.display_name(binding.name)
        if name not in NAMES or binding.node not in nodes or not model.module_owner(binding.owner):continue
        if linker is not None:
            module = linker.by_number[model.unit.module_numbers[model.unit.unit_for_scope(binding.owner).name]]
        else:module = None
        if name in possible(model, module):
            raise ClassUnsupported(nodes[binding.node], f'implicit module annotation binding {name!r} needs its lazy annotation or conditional-index object for value access or mutation', proof='module annotation object protocol')


def emit_exec(emitter, plan):
    from .native_globals_view import store

    model = emitter.model
    if not model.namespace.globals_observed:return ''
    return ''.join(store(emitter, plan.node, name=model.unit.global_name(model.unit.main.name, name))
                   for name in sorted(exec_presence(model, plan.source_unit)))
