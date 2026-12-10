"""Live read-only proxies retaining the existing typed dictionary owner."""
import ast

from .native_types import EMPTY, alternatives


def proxy(kind):
    from .native_mapping_views import view_kind
    return view_kind(kind) and kind.record.mode == 'proxy'


def receiver(kind):
    choices = alternatives(kind)
    return bool(choices) and all(proxy(part) for part in choices)


def from_view(model, plan, node, value):
    from .native_classes import shape
    from .native_mapping_views import view_kind
    choices = alternatives(shape(value))
    if node.attr != 'mapping' or not choices or not all(view_kind(kind) and not proxy(kind) for kind in choices):
        return None
    source = backing_cell(model, value, node, views=True)
    return model.mappings.views.analyze_proxy(plan, node, source)


def backing_cell(model, value, node, *, views=False):
    from .native_classes import Cell, shape
    from .native_mapping_views import view_kind
    choices = alternatives(shape(value))
    if not views and not any(proxy(kind) for kind in choices):return value
    if len(choices) == 1 and (view_kind(choices[0]) if views else proxy(choices[0])):
        return choices[0].record.source
    result = Cell()
    for kind in choices:
        source = kind.record.source if (view_kind(kind) if views else proxy(kind)) else model.cell_for_kind(kind)
        if not model.namespace.contribute(result, source, node, force=True):model.contribute(result, source, node)
    return result


def mapping_constructor_source(model, value, node):
    from .native_classes import ClassUnsupported, shape
    from .native_class_mappings import mapping_kind
    kinds=alternatives(shape(value))
    if any(proxy(kind)for kind in kinds)and not all(proxy(kind)or mapping_kind(kind)and kind.record.category=='dict'for kind in kinds):
        raise ClassUnsupported(node,'a dictionary constructor mixing mappingproxy and iterable sources needs mapping-versus-pairs dispatch per branch',
                               types=(('source',shape(value)),),proof='finite mappingproxy constructor delegation')
    return backing_cell(model,value,node)


def backing(emitter, value, node, *, views=False):
    from .native_classes import Expression, shape
    from .native_mapping_views import view_kind
    from .native_types import union_type
    from .native_unions import project
    owns_backing = view_kind if views else proxy
    parts = alternatives(value.kind)
    if not any(owns_backing(kind) for kind in parts):return value
    if len(parts) == 1:
        if not owns_backing(value.kind):return value
        return Expression('('+value.code+').source.clone()', shape(value.kind.record.source))
    wanted = union_type(*(shape(kind.record.source) if owns_backing(kind) else kind for kind in parts))
    def unwrap(kind, code):
        source = Expression('('+code+').source.clone()', shape(kind.record.source)) if owns_backing(kind) else Expression('('+code+').clone()', kind)
        return emitter.coerce(source, wanted, node)
    return Expression(project(value.kind, value.code, unwrap), wanted)


def emit_attribute(emitter, node):
    from .native_classes import Expression
    if node.attr != 'mapping' or not proxy(emitter.kind(node)):
        return None
    before, owner = emitter.capture(emitter.expression(node.value))
    wanted = emitter.kind(node)
    body = emitter.model.mappings.views.emit(emitter, node, backing(emitter, owner, node, views=True), wanted)
    return Expression('{'+before+body+'}', wanted)


def bind(positional, keywords):
    count=len(positional)+len(keywords)
    if count>1:return None,f'TypeError: mappingproxy() takes at most 1 argument ({count} given)'
    mapping=positional[0]if positional else dict(keywords).get('mapping')
    if mapping is None:return None,"TypeError: mappingproxy() missing required argument 'mapping' (pos 1)"
    return mapping,None


class TypesAdapter:
    NAMES = TYPES = frozenset({'MappingProxyType'})

    @staticmethod
    def analyze(model, plan, node, identity, arguments, positional, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported, domain, shape
        from .native_class_mappings import mapping_kind
        from .native_linked_members import MemberCall
        mapping,error = bind(positional, keywords)
        if error is not None:
            model.exceptions.require(node)
            return MemberCall(factory(EMPTY), error)
        kind = shape(mapping)
        if kind is None and not model.final:return MemberCall(factory())
        choices = alternatives(kind)
        if all(mapping_kind(part) and part.record.flavor in {'dict', 'defaultdict', 'Counter'} for part in choices):
            return MemberCall(model.mappings.views.analyze_proxy(plan, node, mapping, identity=identity))
        name=domain(kind)
        if name in {'none','int','bool','float','complex','list','tuple','tuple_sequence','set'} and len(choices)==1:
            model.exceptions.require(node)
            actual={'none':'NoneType','tuple_sequence':'tuple'}.get(name,name)
            if mapping_kind(kind)and kind.record.flavor=='frozenset':actual='frozenset'
            return MemberCall(factory(EMPTY), 'TypeError: mappingproxy() argument must be a mapping, not '+actual)
        raise ClassUnsupported(node, 'mappingproxy needs a typed builtin dictionary; other mapping or sequence owners need their own delegation protocol',
                               types=(('mapping',kind),), proof='typed mappingproxy backing owner')

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native_classes import Expression, shape
        from .native_class_builtins import _error
        from .native import _string
        wanted = shape(record.result)
        if record.error:return _error(emitter,node,wanted,_string(record.error)+'.to_owned()')
        mapping,_=bind(positional,keywords)
        return Expression(emitter.model.mappings.views.emit(emitter,node,mapping,wanted),wanted)

    @staticmethod
    def match_type(emitter, node, value, name):
        from .native_unions import project
        return project(value.kind, value.code, lambda kind, code: str(proxy(kind)).lower())


def immutable_error(emitter, node, operation):
    support = "doesn't support" if operation == 'deletion' else 'does not support'
    message = f"TypeError: 'mappingproxy' object {support} item {operation}"
    from .native import _string
    return emitter.at('Err::<(),String>('+_string(message)+'.to_owned())',node)


def comparison(emitter, operator, left, right, node):
    if not isinstance(operator,(ast.Eq,ast.NotEq)) or not (proxy(left.kind) or proxy(right.kind)):
        return None
    return emitter.comparison(operator,backing(emitter,left,node),backing(emitter,right,node),node)
