"""Calling a source instance whose class defines ``__call__``.

``obj(*args, **kwargs)`` looks up ``__call__`` on ``type(obj)`` and calls it
with ``obj`` as the first argument (slot_tp_call). Only direct syntactic calls
are lowered here; other consumers of a callable instance (callbacks, keys)
keep a positioned diagnostic instead of the "object is not callable" error.
"""
from dataclasses import dataclass


@dataclass
class InstanceCall:
    branches: dict


def _sites(model):
    if not hasattr(model, 'instance_call_sites'):model.instance_call_sites = {}
    return model.instance_call_sites


def defines_call(model, kind):
    from .native_classes import InstanceType
    if not isinstance(kind, InstanceType):return False
    owner = model.classes[kind.name]
    while owner is not None:
        if '__call__' in owner.methods:return True
        owner = getattr(owner, 'base', None)
    return False


def _member(model, kind, node):
    from .native_classes import ClassUnsupported
    namespace = getattr(model, 'class_namespaces', None)
    if namespace is None:
        raise ClassUnsupported(node, 'source __call__ dispatch needs the retained source class namespace and function reference', proof='instance __call__ dispatch')
    member = namespace.member(model.classes[kind.name], '__call__')
    if getattr(member, 'source_binding_deleted', False) or member.plan is None or member.descriptor != 'function':
        raise ClassUnsupported(node, '__call__ is not a retained ordinary source method here; descriptor or deleted-slot call dispatch is not implemented', proof='instance __call__ dispatch')
    return member


def analyze(provider, plan, node, callee, arguments, positional, keywords, environment):
    from .native_classes import shape, InstanceType, ClassUnsupported, Environment
    from .native_types import alternatives
    from .call_semantics import Argument, CallArguments
    from .native_aot_callables import analyze_values
    model = provider.model
    kind = shape(callee)
    key = (plan.index, id(node))
    choices = alternatives(kind)
    if not any(isinstance(choice, InstanceType) and defines_call(model, choice) for choice in choices):
        _sites(model).pop(key, None)
        return None
    if not all(isinstance(choice, InstanceType) and defines_call(model, choice) for choice in choices):
        raise ClassUnsupported(node, 'calling a union that mixes __call__ instances with other callables needs per-alternative call dispatch; source instances defining __call__ are implemented', types=(('callee', kind),), proof='instance __call__ dispatch')
    metadata = CallArguments((Argument(node.func),) + tuple(arguments.positional), tuple(arguments.keywords))
    result = model.cell(plan, node, identity=('instance_call_result',))
    branches = {}
    joined = None
    for choice in choices:
        member = _member(model, choice, node)
        model.class_namespaces.observe_method(member, node)
        inside = Environment(environment)
        receiver = model.cell_for_kind(choice) if len(choices) > 1 else callee
        site = analyze_values(provider, plan, node, member.function_cell, metadata, [receiver] + list(positional), keywords, inside,
                              identity=('instance_call', choice))
        model.contribute(result, site.result, node)
        branches[choice] = (member, site)
        joined = inside if joined is None else model.join(joined, inside, node, 'instance_call')
    model.replace_environment(environment, joined)
    _sites(model)[key] = InstanceCall(branches)
    return model.remember(plan, node, result)


def emit(emitter, node):
    from .native_classes import Expression
    from .native_module_linking import ClassReferenceType
    from .native_class_binding_contexts import CapturedClassContext
    from .native_aot_callables import emit_values
    from .native_unions import project, union_kind
    from .call_semantics import normalize_call
    record = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if record is None:return None
    lines = []
    before, callee = emitter.capture(emitter.expression(node.func))
    lines.append(before)
    arguments = normalize_call(node)
    positional, keywords = [], []
    for argument in arguments.positional:
        before, value = emitter.capture(emitter.expression(argument.expression));lines.append(before);positional.append(value)
    for argument in arguments.keywords:
        before, value = emitter.capture(emitter.expression(argument.expression));lines.append(before);keywords.append((argument.name, value))
    wanted = emitter.kind(node)

    def branch(kind, code):
        member, site = record.branches[kind]
        reference = emitter.fresh()
        setup = 'let ' + reference + '={(' + code + ').borrow().class_definition.clone()};'
        context = Expression(reference, ClassReferenceType(member.owner.index))
        before, function = emitter.capture(emitter.model.class_namespaces.emit_get(emitter, node, context, member))
        receiver = Expression('(' + code + ').clone()', kind)
        clones = [Expression('(' + value.code + ').clone()', value.kind) for value in positional]
        named = [(name, Expression('(' + value.code + ').clone()', value.kind)) for name, value in keywords]
        outcome = emit_values(emitter, node, site, function, [receiver] + clones, named, wanted,
                              captured_class_context=CapturedClassContext(member, context))
        return '{' + setup + before + outcome.code + '}'
    code = project(callee.kind, callee.code, branch) if union_kind(callee.kind) else branch(callee.kind, callee.code)
    return Expression('{' + ''.join(lines) + code + '}', wanted)


def defines_slot(model, kind, slot):
    from .native_classes import InstanceType
    if not isinstance(kind, InstanceType):return False
    owner = model.classes[kind.name]
    while owner is not None:
        if slot in owner.methods:return True
        owner = getattr(owner, 'base', None)
    return False


def slot_member(model, kind, slot, node):
    from .native_classes import ClassUnsupported
    namespace = getattr(model, 'class_namespaces', None)
    if namespace is None:
        raise ClassUnsupported(node, 'source ' + slot + ' dispatch needs the retained source class namespace and function reference', proof='source ' + slot + ' dispatch')
    member = namespace.member(model.classes[kind.name], slot)
    if getattr(member, 'source_binding_deleted', False) or member.plan is None or member.descriptor != 'function':
        raise ClassUnsupported(node, slot + ' is not a retained ordinary source method here; descriptor or deleted-slot dispatch is not implemented', proof='source ' + slot + ' dispatch')
    namespace.observe_method(member, node)
    return member
