"""Metadata of source function objects (Objects/funcobject.c, CPython 3.14).

A function object takes both from its code object when the ``def`` or
``lambda`` executes: ``__name__`` is the definition name (``<lambda>`` for a
lambda) and ``__qualname__`` is the compiler's qualified name, which prefixes
enclosing class names and ``<enclosing function>.<locals>`` (Python/compile.c
compiler_set_qualname); a name declared ``global`` in its enclosing scope keeps
only its own name. ``__module__`` is the defining module's ``__name__`` when the
definition runs. Native functions retain their original module name where
the binding is stable. The native
functools.wraps consumer can replace these attributes during decoration.
"""
import ast

NAMES = frozenset({'__name__', '__qualname__', '__module__', '__doc__', '__wrapped__'})


def _definitions(model):
    table = getattr(model, 'native_function_definitions', None)
    if table is None:
        table = model.native_function_definitions = {}
        # A nonlinked program has its single main unit.
        for unit in getattr(model.unit, 'executable_source_units', None) or (model.unit,):
            parents = {}
            for parent in ast.walk(unit.tree):
                for child in ast.iter_child_nodes(parent):
                    parents[id(child)] = parent
            for node in ast.walk(unit.tree):
                if isinstance(node, (ast.FunctionDef, ast.Lambda)):
                    table[model.unit.ordinal(node)] = (node, parents, getattr(unit, 'name', None) or '__main__')
    return table


def _qualname(node, parents):
    name = node.name if isinstance(node, ast.FunctionDef) else '<lambda>'
    parts = [name]
    scope = parents.get(id(node))
    first = True
    while scope is not None:
        if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            if first and isinstance(node, ast.FunctionDef) and any(
                    isinstance(item, ast.Global) and node.name in item.names for item in ast.walk(scope)):
                return name
            parts.append((scope.name if not isinstance(scope, ast.Lambda) else '<lambda>') + '.<locals>')
            first = False
        elif isinstance(scope, ast.ClassDef):
            parts.append(scope.name)
            first = False
        scope = parents.get(id(scope))
    return '.'.join(reversed(parts))


def _value(model, definition, name):
    node, parents, module = _definitions(model)[definition]
    if name == '__module__':
        return module
    if name == '__name__':
        return node.name if isinstance(node, ast.FunctionDef) else '<lambda>'
    if name == '__doc__':
        return ast.get_docstring(node, clean=False) if isinstance(node, ast.FunctionDef) else None
    if isinstance(node, ast.Lambda):
        plan = model.lexical.plans.get(definition)
        qualified = getattr(plan, 'qualified_name', None)
        if qualified is not None:
            return qualified
    return _qualname(node, parents)


def analyze(model, plan, node, receiver_kind):
    from .native_aot_callables import function_kind
    from .native_classes import Cell
    if getattr(node, 'attr', None) not in NAMES or not function_kind(receiver_kind):return None
    if receiver_kind.builtins or receiver_kind.members or receiver_kind.methods or not receiver_kind.definitions:return None
    table = _definitions(model)
    if any(definition not in table for definition in receiver_kind.definitions):return None
    name = node.attr
    if name == '__module__':
        from .native_module_linking import names_rebound
        from .native_classes import ClassUnsupported
        if any(table[definition][2] in names_rebound(model) for definition in receiver_kind.definitions):
            raise ClassUnsupported(node, 'function __module__ needs the module __name__ captured when the function was created',
                                   proof='function definition-time module name')
    if name == '__wrapped__':
        targets = getattr(model, 'wraps_metadata_targets', {})
        wrapped = [targets[definition] for definition in receiver_kind.definitions if definition in targets]
        if not wrapped:return None
        result = model.cell(plan, node)
        for value in wrapped:
            if not model.namespace.contribute(result, value, node, force=True):model.contribute(result, value, node)
    elif name == '__doc__':
        result = model.cell(plan, node, 'union', (Cell('none'), Cell('str')))
    else:
        result = model.cell(plan, node, 'str')
    model.__dict__.setdefault('function_metadata_reads', {})[(plan.index, id(node))] = name
    return result


def text_code(emitter, name, function):
    """Read a metadata string, or optional docstring, from an evaluated function."""
    from .native_callable_carriers import dispatch
    from .native_functools_wraps import TEXT_FIELDS, metadata_kind
    from .native import _string
    if name == '__module__':
        from .native_classes import ClassUnsupported
        from .native_module_linking import names_rebound
        if any(_value(emitter.model, definition, name) in names_rebound(emitter.model)
               for definition in function.kind.definitions):
            raise ClassUnsupported(emitter.plan.node, 'function __module__ needs the module __name__ captured when the function was created',
                                   proof='function definition-time module name')

    def text(definition):
        value = _value(emitter.model, definition, name)
        if value is None:return 'None'
        value = 'NativeText::from(' + _string(value) + ')'
        return f'Some({value})' if name == '__doc__' else value

    texts = {definition: text(definition) for definition in function.kind.definitions}
    if len(set(texts.values())) == 1 and not any(metadata_kind(emitter.model, target) for target in texts):
        return '{let _=&(' + function.code + ');' + next(iter(texts.values())) + '}'

    def branch(target, payload):
        if metadata_kind(emitter.model, target) is None:return texts[target]
        field = TEXT_FIELDS[name]
        value = emitter.fresh()
        return (f'{{let {value}={payload}.wraps_metadata.borrow().as_ref().map(|value|value.{field}.clone());'
                f'{value}.unwrap_or_else(||{texts[target]})}}')

    return dispatch(emitter, function.kind, function.code, branch, borrow=True)


def emit(emitter, node):
    from .native_classes import Expression
    from .native_callable_carriers import dispatch
    from .native_functools_wraps import metadata_kind
    from .native_types import NullableType
    name = getattr(emitter.model, 'function_metadata_reads', {}).get((emitter.plan.index, id(node)))
    if name is None:return None
    before, function = emitter.capture(emitter.expression(node.value))
    wanted = emitter.kind(node)
    if name == '__wrapped__':
        error = '"AttributeError: \'function\' object has no attribute \'__wrapped__\'".to_owned()'

        def branch(target, payload):
            kind = metadata_kind(emitter.model, target)
            if kind is None:return emitter.at(f'Err::<{emitter.rust_type(wanted)},String>({error})', node)
            saved = emitter.fresh()
            value = emitter.at(f'{saved}.ok_or_else(||{error})', node)
            converted = emitter.coerce(Expression(value, kind), wanted, node)
            return f'{{let {saved}={payload}.wraps_metadata.borrow().as_ref().map(|value|value.wrapped.clone());{converted}}}'

        code = dispatch(emitter, function.kind, function.code, branch, borrow=True)
        return Expression('{' + before + code + '}', wanted)
    value = Expression('{' + before + text_code(emitter, name, function) + '}', NullableType('str') if name == '__doc__' else 'str')
    return Expression(emitter.coerce(value, wanted, node), wanted)
