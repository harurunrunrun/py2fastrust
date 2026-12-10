"""Metadata of source class objects with a statically known hierarchy.

``C.__name__`` and ``C.__qualname__`` come from the class statement and its
enclosing classes, and ``C.__module__`` from the defining module's ``__name__``
(stored in the class namespace by the compiler). Native class statements
execute once and writes to these special names stay positioned diagnostics, so
each is a constant of the class definition. A class body that binds one of
these names itself keeps the existing metadata diagnostic.
"""
import ast

from .native_types import TupleType, alternatives

NAMES = frozenset({'__name__', '__qualname__', '__module__'})
HIERARCHY = frozenset({'__bases__', '__mro__'})


def source_docstring(node):
    """CPython's compiler removes indentation and preserves blank lines."""
    if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    source = ast.get_docstring(node, clean=False)
    if source is None:
        return None
    first, *body = source.expandtabs().split('\n')
    indents = [len(line) - len(line.lstrip(' ')) for line in body]
    margin = min((indent for line, indent in zip(body, indents) if indent < len(line)), default=0)
    return '\n'.join([first.lstrip(' '), *(line[min(margin, indent):] for line, indent in zip(body, indents))])


def _value(namespaces, owner, name):
    if name == '__name__':return owner.node.name
    if name == '__qualname__':return namespaces.qualname(owner)
    return owner.module_name


def _hierarchy_kind(owner, name):
    from .native_class_inheritance import _ancestors, direct_bases
    from .native_module_linking import ClassReferenceType
    from .native_type_objects import BuiltinClass

    if name == '__bases__':
        bases = tuple(ClassReferenceType(parent.index) for parent in direct_bases(owner))
        return TupleType(bases or (BuiltinClass('object'),))
    classes = tuple(ClassReferenceType(definition.index) for definition in (owner, *_ancestors(owner)))
    return TupleType((*classes, BuiltinClass('object')))


def analyze(namespaces, plan, node, receiver_kind):
    from .native_classes import ClassUnsupported
    from .native_module_linking import ClassReferenceType, names_rebound
    from .native_type_objects import BuiltinClass, class_kind

    name = getattr(node, 'attr', None)
    if name not in NAMES | HIERARCHY | {'__doc__'}:
        return None
    choices = alternatives(receiver_kind)
    if name in NAMES and all(isinstance(choice, (ClassReferenceType, BuiltinClass)) for choice in choices):
        owners = [namespaces.owners[choice.definition] for choice in choices if isinstance(choice, ClassReferenceType)]
    elif all(isinstance(choice, ClassReferenceType) for choice in choices):
        owners = [namespaces.owners[choice.definition] for choice in choices]
    else:
        return None
    if any(name in namespaces.own_names.get(owner.index, ()) for owner in owners):return None
    model = namespaces.model
    if name == '__module__' and any(owner.module_name in names_rebound(model) for owner in owners):
        raise ClassUnsupported(node, 'class __module__ needs the module __name__ captured when the class was created',
                               proof='class definition-time module name')
    namespaces.__dict__.setdefault('metadata_reads', {})[(plan.index, id(node))] = name
    if name in NAMES:
        return model.cell(plan, node, 'str')
    result = model.cell(plan, node)
    for owner in owners:
        if name == '__doc__':
            kind = 'none' if source_docstring(owner.node) is None else 'str'
        else:
            if owner.abc_hierarchy and (name == '__mro__' or owner.abc_root):
                raise ClassUnsupported(node, 'class ancestry exposing abc.ABC needs its retained standard-class object',
                                       proof='ABC class-object ancestry')
            if owner.base is None and owner.node.bases:
                raise ClassUnsupported(node, 'class ancestry metadata for a non-source base needs its class-object adapter',
                                       proof='static source-class ancestry')
            model.class_ancestry_required = True
            class_kind(model, 'object')
            kind = _hierarchy_kind(owner, name)
        model.namespace.contribute(result, model.cell_for_kind(kind), node, force=True)
    return result


def emit(namespaces, emitter, node, receiver):
    from .native_classes import Expression
    from .native_unions import project, union_kind
    from .native_module_linking import ClassReferenceType
    from .native_types import tuple_code
    from .native import _string
    name = getattr(namespaces, 'metadata_reads', {}).get((emitter.plan.index, id(node)))
    if name is None:return None

    def branch(kind, code):
        owner = namespaces.owners[kind.definition] if isinstance(kind, ClassReferenceType) else None
        if name in NAMES:
            text = _value(namespaces, owner, name) if owner is not None else 'builtins' if name == '__module__' else kind.name
            raw = Expression('{let _=&(' + code + ');NativeText::from(' + _string(text) + ')}', 'str')
        elif name == '__doc__':
            text = source_docstring(owner.node)
            value = '()' if text is None else 'NativeText::from(' + _string(text) + ')'
            raw = Expression('{let _=&(' + code + ');' + value + '}', 'none' if text is None else 'str')
        else:
            raw_kind = _hierarchy_kind(owner, name)
            steps = []
            current = emitter.fresh()
            steps.append(f'let {current}=&({code});')
            from .native_class_inheritance import source_reference
            fields = []
            for field in raw_kind.fields:
                if not isinstance(field, ClassReferenceType):
                    fields.append(field.rust)
                    continue
                target = namespaces.owners[field.definition]
                reference = source_reference(owner, target, current)
                fields.append('('+reference+').clone()')
            raw = Expression('{' + ''.join(steps) + tuple_code(fields) + '}', raw_kind)
        return emitter.coerce(raw, emitter.kind(node), node)
    code = project(receiver.kind, receiver.code, branch) if union_kind(receiver.kind) else branch(receiver.kind, receiver.code)
    return Expression(code, emitter.kind(node))
