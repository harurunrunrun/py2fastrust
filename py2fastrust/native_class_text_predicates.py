"""Direct and retained str/bytes predicates use the same typed kernels."""

from dataclasses import dataclass

from .native_text_predicates import STR_PREDICATES, BYTES_PREDICATES
from .native_types import alternatives


@dataclass(frozen=True)
class TextPredicate:
    receiver: str
    name: str
    bound: bool
    _native_text_predicate = True
    _native_stored_reference = True
    _native_reference_cloneable = True

    @property
    def _native_kind_tag(self):
        return f'text_predicate_{self.receiver}_{self.name}_{int(self.bound)}'

    @property
    def _native_python_type_name(self):
        return 'builtin_function_or_method' if self.bound else 'method_descriptor'


def _kind(receiver_kind, name):
    from .native_classes import domain
    tag = domain(receiver_kind)
    if tag == 'str' and name in STR_PREDICATES or tag == 'bytes' and name in BYTES_PREDICATES:
        return tag
    return None


def is_method(kind):
    return isinstance(kind, TextPredicate)


def _method(receiver, name):
    from .native_aot_callables import function_kind
    from .native_type_objects import BuiltinClass
    from .references import BuiltinIdentity

    if name not in STR_PREDICATES:
        return None
    bound = _kind(receiver, name)
    if bound is not None:
        return TextPredicate(bound, name, True)
    owner = None
    if isinstance(receiver, BuiltinClass):
        owner = receiver.name
    elif function_kind(receiver) and len(receiver.targets) == 1 and isinstance(receiver.targets[0], BuiltinIdentity):
        owner = receiver.targets[0].name
    kind = _kind(owner, name)
    if kind is not None:
        return TextPredicate(kind, name, False)
    return None


def descriptor_candidate(receiver, name):
    member = _method(receiver, name)
    return member is not None and not member.bound


def acquire(model, plan, node, receiver):
    from .native_classes import shape

    if node.attr not in STR_PREDICATES:
        return None
    members = [_method(kind, node.attr) for kind in alternatives(shape(receiver))]
    if any(member is None for member in members):
        return None
    result = model.cell(plan, node)
    for member in members:
        model.namespace.contribute(result, model.cell_for_kind(member), node, force=True)
    model.__dict__.setdefault('text_predicate_attributes', set()).add((plan.index, id(node)))
    return result


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project

    if (emitter.plan.index, id(node)) not in getattr(emitter.model, 'text_predicate_attributes', ()):
        return None
    setup, receiver = emitter.capture(emitter.expression(node.value))

    def retain(kind, code):
        member = _method(kind, node.attr)
        payload = '(' + code + ').clone()' if member.bound else '()'
        return emitter.coerce(Expression(payload, member), wanted, node)

    return Expression('{' + setup + project(receiver.kind, receiver.code, retain) + '}', wanted)


def _request(model, kind, name):
    model.__dict__.setdefault('framed_text_predicates', set()).add((kind, name, False))


def _error_message(kind, name, count, keywords):
    if keywords:
        return f'TypeError: {kind}.{name}() takes no keyword arguments'
    if count:
        return f'TypeError: {kind}.{name}() takes no arguments ({count} given)'
    return None


def analyze(model, plan, node, receiver, arguments, keywords):
    from .native_classes import shape
    kind = _kind(shape(receiver), node.func.attr)
    if kind is None:
        return None
    if not arguments and not keywords:
        _request(model, kind, node.func.attr)
    return model.cell(plan, node, 'bool')


def emit(emitter, node, receiver, arguments, keywords, wanted):
    name = node.func.attr
    kind = _kind(receiver.kind, name)
    if kind is None:
        return None
    return emit_call(emitter, node, TextPredicate(kind, name, True), receiver.code, arguments, keywords, wanted)


def analyze_call(model, plan, node, member, positional, keywords):
    from .native_classes import shape

    actual = positional if member.bound else positional[1:]
    matches = member.bound or (positional and member.receiver in alternatives(shape(positional[0])))
    if matches and not actual and not keywords:
        _request(model, member.receiver, member.name)
    return model.cell(plan, node, 'bool', identity=('text_predicate', member))


def emit_call(emitter, node, member, callee, positional, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_unions import project

    owner, name = member.receiver, member.name
    rust = emitter.rust_type(wanted)

    def fail(message):
        return emitter.at(f'Err::<{rust},String>({message})', node)

    def predicate(kind, code):
        if kind != owner:
            typename = _type_name(emitter, Expression(code, kind), node)
            message = _string(f"TypeError: descriptor '{name}' for '{owner}' objects doesn't apply to a '{{}}' object")
            return fail(f'format!({message},{typename})')
        count = len(positional) if member.bound else len(positional) - 1
        error = _error_message(owner, name, count, keywords)
        if error is not None:
            return fail(_string(error) + '.to_owned()')
        view = '.as_str()' if owner == 'str' else '.as_slice()'
        value = Expression(f'native_{owner}_{name}(({code}){view})', 'bool')
        return emitter.coerce(value, wanted, node)

    if member.bound:
        code = predicate(owner, callee)
    elif positional:
        receiver = positional[0]
        code = project(receiver.kind, receiver.code, predicate)
    else:
        code = fail(_string(f'TypeError: unbound method {owner}.{name}() needs an argument') + '.to_owned()')
    return Expression(code, wanted)


def runtime(model):
    from .native_text_predicates import render_helpers
    requests = getattr(model, 'framed_text_predicates', None)
    return render_helpers(requests, model.string_mode) if requests else ''
