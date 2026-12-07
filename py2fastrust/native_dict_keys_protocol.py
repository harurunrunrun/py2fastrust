"""dict(obj) for a source instance with keys(): PyDict_Merge's keys()/__getitem__ path.

CPython prefers the mapping protocol whenever the argument has a ``keys``
attribute: it calls ``obj.keys()``, iterates the result and stores
``obj[key]`` for each key in order, never using ``__iter__``.
"""
from dataclasses import dataclass


@dataclass
class KeysMerge:
    keys_member: object
    keys_site: object
    source: object
    item_member: object
    item_site: object


def _sites(model):
    if not hasattr(model, 'dict_keys_merges'):model.dict_keys_merges = {}
    return model.dict_keys_merges


def analyze(mappings, plan, node, record, source, environment):
    from .native_classes import shape, InstanceType, ClassUnsupported, Cell
    from .native_instance_calls import defines_slot, slot_member
    from .native_aot_callables import analyze_values
    from .call_semantics import Argument, CallArguments
    model = mappings.model
    kind = shape(source)
    if not isinstance(kind, InstanceType) or not defines_slot(model, kind, 'keys'):return False
    if not defines_slot(model, kind, '__getitem__'):
        raise ClassUnsupported(node, 'dict() of an object with keys() but no source __getitem__ needs the TypeError path', types=(('source', kind),), proof='dict keys/__getitem__ merge protocol')
    keys_member = slot_member(model, kind, 'keys', node)
    keys_site = analyze_values(model.callable_cells, plan, node, keys_member.function_cell, CallArguments((Argument(node),), ()), [source], [], environment,
                               identity=('dict_keys_merge', 'keys'))
    keys = keys_site.result
    if shape(keys) is None:
        if model.final:raise ClassUnsupported(node, 'the keys() result of this dict() source remains unresolved', proof='dict keys/__getitem__ merge protocol')
        _sites(model)[(plan.index, id(node))] = None
        return True
    iterator = model.iterators.source(plan, node, keys, ('dict_keys_merge',), environment=environment)
    key = model.iterators.demand(plan, node, Cell(iterator), environment)
    item_member = slot_member(model, kind, '__getitem__', node)
    item_site = analyze_values(model.callable_cells, plan, node, item_member.function_cell, CallArguments((Argument(node), Argument(node)), ()),
                               [source, key], [], environment, identity=('dict_keys_merge', '__getitem__'))
    mappings.contribute_key(record, key, node)
    model.contribute(record.value, item_site.result, node)
    _sites(model)[(plan.index, id(node))] = KeysMerge(keys_member, keys_site, iterator, item_member, item_site)
    return True


def emit(mappings, emitter, node, owner, source):
    from .native_classes import Expression, shape
    from .native_module_linking import ClassReferenceType
    from .native_class_binding_contexts import CapturedClassContext
    from .native_aot_callables import emit_values
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site is None:return None
    holder, reference = emitter.fresh(), emitter.fresh()
    code = 'let ' + holder + '=(' + source.code + ').clone();let ' + reference + '={' + holder + '.borrow().class_definition.clone()};'

    def call(member, call_site, arguments):
        context = Expression(reference, ClassReferenceType(member.owner.index))
        before, function = emitter.capture(emitter.model.class_namespaces.emit_get(emitter, node, context, member))
        outcome = emit_values(emitter, node, call_site, function, arguments, [], shape(call_site.result),
                              captured_class_context=CapturedClassContext(member, context))
        more, outcome = emitter.capture(outcome)
        return before + more, outcome
    before, keys = call(site.keys_member, site.keys_site, [Expression(holder + '.clone()', source.kind)])
    code += before
    setup, cursor = emitter.capture(emitter.model.iterators.construct(emitter, node, keys, kind=site.source))
    pulled = emitter.model.iterators.pull(emitter, node, cursor)
    key = emitter.fresh()
    before, value = call(site.item_member, site.item_site, [Expression(holder + '.clone()', source.kind), Expression(key + '.clone()', pulled.kind)])
    store = mappings._set(emitter, node, owner, Expression(key, pulled.kind), value)
    code += setup + 'while let Some(' + key + ')=(' + pulled.code + '){' + before + store + '}'
    return code
