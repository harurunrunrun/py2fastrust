"""Finite alternatives carry existing registered cursor handles directly.

The ordinary native union enum owns the selected Rc handle. It is not another
Python iterator object and must never allocate or reset an underlying cursor.
"""
from .native_types import alternatives, union_type


def members(registry,kind):
    parts=alternatives(kind)
    return parts if len(parts)>1 and all(registry.owns(part)for part in parts)else()


def mixed_members(registry,kind):
    parts=alternatives(kind)
    if len(parts)<2:return ()
    count=sum(registry.owns(part) for part in parts)
    return parts if 0<count<len(parts) else ()


def analyze_mixed(registry,plan,node,value,identity,environment):
    from .native_classes import Environment,shape

    parts=mixed_members(registry,shape(value))
    if not parts:return None
    model=registry.model
    cursors={}
    branches=[]
    for part in parts:
        source=model.namespace.representation(part,[value],node)
        inside=Environment(environment) if environment is not None else None
        cursors[part]=registry.source(plan,node,source,('mixed_source',identity,part),environment=inside)
        if inside is not None:branches.append(inside)
    if branches:
        joined=branches[0]
        for branch in branches[1:]:joined=model.join(joined,branch,node,('mixed_iterator_construction',identity))
        model.replace_environment(environment,joined)
    result=union_type(*cursors.values())
    registry.mixed_sources.setdefault((plan.index,id(node)),{})[identity]=(result,cursors)
    return result


def construct_mixed(registry,emitter,node,source,wanted,not_iterable):
    parts=mixed_members(registry,source.kind)
    if not parts:return None
    from .native_classes import ClassUnsupported,Expression
    from .native_unions import project

    sites=registry.mixed_sources.get((emitter.plan.index,id(node)),{})
    if wanted is None:
        site=sites.get(None)
    else:
        site=next((candidate for candidate in sites.values()
                   if candidate[0]==wanted and all(part in candidate[1] for part in parts)),None)
    if site is None or not all(part in site[1] for part in parts):
        raise ClassUnsupported(node,'the mixed iterable and iterator alternatives lack their original typed cursor construction site',
                               types=(('source',source.kind),('target',wanted)),proof='mixed source cursor construction')
    result,cursors=site
    if not hasattr(registry,'mixed_emitted'):
        from .native_owned_kinds import register
        registry.mixed_emitted={}
        register(emitter.model,lambda:registry.mixed_emitted)
    registry.mixed_emitted[result]=None

    def branch(part,code):
        operand=Expression(f'({code}).clone()',part)
        cursor=registry.construct(emitter,node,operand,kind=cursors[part],not_iterable=not_iterable)
        return emitter.coerce(cursor,result,node)

    return Expression(project(source.kind,source.code,branch),result)


def signature(kind):
    from .native_class_iterators import iterator_kind
    return kind.index if iterator_kind(kind)else kind


def item(registry,kind):
    parts=members(registry,kind)
    if not parts:return None
    from .native_classes import Cell
    # Retain the actual producer cells, including mutable allocation origins.
    # No source element cell is widened merely to transport the alternative.
    return Cell('union',tuple(part.record.element for part in parts))


def construct(registry,emitter,node,source,wanted):
    if not members(registry,source.kind):return None
    from .native_classes import Expression,ClassUnsupported
    if wanted is None or wanted==source.kind:return source
    if not(registry.owns(wanted)or members(registry,wanted)):
        raise ClassUnsupported(node,'this existing cursor alternative cannot be reconstructed as a different source-cursor family; a proved identity-preserving cursor ABI is required',types=(('source',source.kind),('target',wanted)),proof='existing cursor-handle alternative transport')
    return Expression(emitter.coerce(source,wanted,node),wanted)


def pull(registry,emitter,node,value,active):
    if not members(registry,value.kind):return None
    from .native_classes import Expression,shape,ClassUnsupported
    from .native_unions import project
    wanted=shape(item(registry,value.kind))
    if wanted is None:
        raise ClassUnsupported(node,'the finite cursor alternatives do not yet have a resolved yielded-value representation',types=(('iterator',value.kind),),proof='resolved finite cursor element ABI')
    def branch(kind,code):
        # The containing enum is captured by the ordinary pull boundary. Its
        # existing Rc payload therefore outlives every provider loan here.
        # Borrow it directly rather than borrowing a temporary Rc clone.
        pulled=registry._pull(emitter,node,Expression('('+code+')',kind),active)
        current=emitter.fresh()
        converted=emitter.coerce(Expression(current,pulled.kind),wanted,node)
        return '('+pulled.code+').map(|'+current+'|'+converted+')'
    return Expression(project(value.kind,value.code,branch),wanted)


def mark_emitted(registry,kind):
    for part in members(registry,kind)or(kind,):
        if registry.owns(part):part.record.emitted=True
