"""Definition-time functools.cached_property over ordinary instance slots."""
from dataclasses import dataclass

from .native_types import EMPTY, alternatives


@dataclass
class CachedRead:
    owner: object
    member: object
    call: object = None


def sites(model):
    active = getattr(model, 'cached_property_reads', None)
    if active is None:
        model.cached_property_reads = active = {}
        from .native_callback_effects import register
        register(model, lambda plan, node: (plan.index, id(node)) in active and active[plan.index, id(node)].call is not None)
    return active


def _declares_dict(model, owner):
    from .native_class_inheritance import _ancestors

    names = model.class_namespaces.own_names
    return any('__slots__' not in names[entry.index] for entry in (owner, *_ancestors(owner)))


def analyze(model, plan, node, receiver, environment):
    from .call_semantics import Argument, CallArguments
    from .native_abrupt_values import bottom
    from .native_aot_callables import analyze_values
    from .native_classes import ClassUnsupported, Environment, InstanceType, shape

    key = (plan.index, id(node))
    active = getattr(model, 'cached_property_reads', None)
    if active is not None:
        active.pop(key, None)
    name = model.resolved_name(plan, node)
    kind = shape(receiver)
    classes = [model.classes[part.name] for part in alternatives(kind) if isinstance(part, InstanceType)]
    selected = [(owner, member) for owner in classes if (member := model.class_namespaces.lookup(owner, name)) is not None
                and member.descriptor == 'cached_property']
    if not selected:
        return None
    if not isinstance(kind, InstanceType):
        raise ClassUnsupported(node, 'cached_property lookup through finite receiver alternatives needs per-class cache slots',
                               types=(('receiver', kind),), proof='concrete instance cache')
    owner, member = selected[0]
    site = CachedRead(owner, member)
    sites(model)[key] = site
    if not _declares_dict(model, owner):
        return bottom(model, plan, node)
    model.class_namespaces.observe_method(member, node)
    field = model.field(owner, name, node, writing=True, property_fallback=True)
    inside = Environment(environment)
    call = analyze_values(model.callable_cells, plan, node, member.function_cell, CallArguments((Argument(node),), ()),
                          [receiver], [], inside, identity=('cached_property', member.owner.index, name))
    model.namespace.contribute(field, call.result, node, force=True)
    model.replace_environment(environment, model.join(environment, inside, node, 'cached_property_miss'))
    site.call = call
    return model.remember(plan, node, field)


def prepare_delete(model, owner, node, name):
    from .native_classes import Cell

    registry = getattr(model, 'class_namespaces', None)
    member = registry.lookup(owner, name) if registry is not None else None
    if member is None or member.descriptor != 'cached_property':
        return False
    field = model.field(owner, name, node, property_fallback=True)
    model.namespace.contribute(field, Cell(EMPTY), node, force=True)
    return True


def emit(emitter, node, receiver, wanted, site):
    from .native import _string
    from .native_aot_callables import emit_values
    from .native_classes import Expression, shape
    from .native_copy_scalar_fields import load, store
    from .native_module_linking import ClassReferenceType

    owner, member = site.owner, site.member
    if site.call is None:
        error = _string(f"TypeError: No '__dict__' attribute on {owner.node.name!r} instance to cache {member.name!r} property.")
        failed = emitter.at(f'Err::<{emitter.rust_type(wanted)},String>({error}.to_owned())', node)
        return Expression(failed, wanted)

    name, clsref, computed, hit = member.name, emitter.fresh(), emitter.fresh(), emitter.fresh()
    index = list(owner.fields).index(name)
    field_kind = shape(owner.fields[name].cell)
    prefix = f'let {clsref}={{{receiver.code}.borrow().class_definition.clone()}};'
    registry = emitter.model.class_namespaces
    reference = Expression(clsref, ClassReferenceType(owner.index))
    callback = registry.emit_get(emitter, node, reference, member, instance=True, owner=owner)
    call_kind = shape(site.call.result)
    computed_value = emit_values(emitter, node, site.call, callback, [Expression(receiver.code + '.clone()', receiver.kind)],
                                 [], call_kind, source_call_location=node)
    body = prefix + f'let {computed}={computed_value.code};'
    store_value = emitter.coerce(Expression(computed + '.clone()', call_kind), field_kind, node)
    stored = store(emitter.model, owner, receiver.code, index, store_value)
    body += stored + emitter.coerce(Expression(computed, call_kind), wanted, node)
    cached = load(emitter.model, owner, receiver.code, index)
    selected = emitter.coerce(Expression(hit, field_kind), wanted, node)
    return Expression(f'{{let {hit}={{{cached}}};match {hit}{{Some({hit})=>{selected},None=>{{{body}}}}}}}', wanted)
