"""Canonical numeric __round__ descriptors over the typed round kernels."""

import ast
from dataclasses import dataclass

from .native_class_round import INTEGRAL
from .native_int_enum import EnumMember
from .native_types import EMPTY, EmptyType, alternatives, kind_tag, union_type


@dataclass(frozen=True)
class RoundMethod:
    owner: str
    receiver: object = None

    _native_round_method = True
    _native_stored_reference = True
    _native_reference_cloneable = True

    @property
    def _native_kind_tag(self):
        receiver = 'descriptor' if self.receiver is None else kind_tag(self.receiver)
        return f'round_method_{self.owner}_{receiver}'

    @property
    def _native_python_type_name(self):
        return 'method_descriptor' if self.receiver is None else 'builtin_function_or_method'


def _integer(kind):
    return kind in INTEGRAL or isinstance(kind,EnumMember)


def _method(kind):
    from .native_aot_callables import function_kind
    from .native_type_objects import BuiltinClass, legacy_class

    if _integer(kind):
        return RoundMethod('int',kind)
    if kind=='float':
        return RoundMethod('float',kind)
    if function_kind(kind) and len(kind.targets)==1:
        kind = legacy_class(kind.targets[0])
    if isinstance(kind,BuiltinClass) and kind.name in {'int','bool','float'}:
        return RoundMethod('float' if kind.name=='float' else 'int')
    return None


def supports(kind, name):
    return name=='__round__' and all(_method(part) is not None for part in alternatives(kind))


def acquire(model, plan, node, receiver):
    from .native_classes import shape

    kind = shape(receiver)
    if not supports(kind,node.attr):
        return None
    result = model.cell(plan,node)
    for part in alternatives(kind):
        model.namespace.contribute(result,model.cell_for_kind(_method(part)),node,force=True)
    model.__dict__.setdefault('round_method_attributes',set()).add((plan.index,id(node)))
    return result


def read(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project

    if (emitter.plan.index,id(node)) not in getattr(emitter.model,'round_method_attributes',()):
        return None
    setup, owner = emitter.capture(emitter.expression(node.value))

    def retain(kind, code):
        method = _method(kind)
        payload = f'({code}).clone()' if method.receiver is not None else f'{{let _=&({code});()}}'
        return emitter.coerce(Expression(payload,method),wanted,node)

    return Expression('{' + setup + project(owner.kind,owner.code,retain) + '}',wanted)


def _matches(method, kind):
    return kind=='float' if method.owner=='float' else _integer(kind)


def analyze_call(model, plan, node, method, positional, keywords, environment):
    from .native_classes import ClassUnsupported, Environment, shape
    from .native_index_protocol import has_source_index
    from .native_source_lengths import analyze_slot

    key = ('explicit_round',method)
    model.exceptions.require(node)
    if method.receiver is None and not positional:
        return model.cell(plan,node,EMPTY,identity=key)
    owners = (method.receiver,) if method.receiver is not None else alternatives(shape(positional[0]))
    arguments = positional if method.receiver is not None else positional[1:]
    if None in owners and not model.final:
        return model.cell(plan,node,identity=key)
    if keywords or len(arguments)>1 or not any(_matches(method,part) for part in owners):
        return model.cell(plan,node,EMPTY,identity=key)
    digits = alternatives(shape(arguments[0])) if arguments else ('none',)
    if None in digits and not model.final:
        return model.cell(plan,node,identity=key)
    rejects_receiver = not all(_matches(method,part) for part in owners)
    results = [EMPTY] if rejects_receiver else []
    joined = Environment(environment) if rejects_receiver else None
    for part in digits:
        branch = Environment(environment)
        if has_source_index(model,part):
            site = analyze_slot(model,plan,node,model.cell_for_kind(part),branch,'__index__',key)
            if site is None:
                raise ClassUnsupported(node,'explicit __round__ needs its retained ndigits __index__ callback',
                                       types=(('ndigits',part),),proof='round descriptor integer-index protocol')
            returned = alternatives(shape(site.callback.result))
            if any(choice in {'bool','int_bool'} or isinstance(choice,EnumMember) for choice in returned):
                raise ClassUnsupported(node,'ndigits __index__ can return an int subclass; Python warns and this warning protocol is not implemented',
                                       types=(('__index__ result',returned),),proof='round index return warning protocol')
        else:
            returned = (part,)
        if 'wide' in returned:
            raise ClassUnsupported(node,'this ndigits value needs wide integer rounding semantics',
                                   types=(('ndigits',part),),proof='native round digit count range')
        for choice in returned:
            valid = _integer(choice) or part=='none'
            results.append(('float' if method.owner=='float' and part!='none' else 'int') if valid else EMPTY)
        joined = branch if joined is None else model.join(joined,branch,node,'round_descriptor_digits')
    if joined is not None:
        model.replace_environment(environment,joined)
    return model.cell(plan,node,union_type(*results),identity=key)


def emit_call(emitter, node, method, callee, positional, keywords, wanted):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_class_round import emit_values
    from .native_classes import Expression, shape
    from .native_int_enum import as_int
    from .native_source_lengths import emit_slot, sites
    from .native_unions import project

    def fail(message):
        return _error(emitter,node,wanted,_string(message)+'.to_owned()').code

    def typename(value):
        if isinstance(value.kind,EnumMember):
            return _string(emitter.model.int_enums[value.kind.index].node.name)
        return _type_name(emitter,value,node)

    def keyword_owner(number):
        if method.receiver is None:
            return _string(method.owner)
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='__round__':
            original = emitter.model.records.get((emitter.plan.index,id(node.func.value)))
            expanded = any(isinstance(arg,ast.Starred) for arg in node.args) or any(kw.arg is None for kw in node.keywords)
            # CPython's direct method-call opcode keeps the original defining descriptor.
            if original is not None and supports(shape(original),node.func.attr) and not expanded:
                return _string(method.owner)
        return typename(number)

    def round_value(kind, code):
        number = Expression(f'({code}).clone()',kind)
        if isinstance(kind,EmptyType):
            return emitter.coerce(number,wanted,node)
        if not _matches(method,kind):
            message = _string(f"TypeError: descriptor '__round__' for '{method.owner}' objects doesn't apply to a '{{}}' object")
            return _error(emitter,node,wanted,f'format!({message},{typename(number)})').code
        if keywords:
            owner = keyword_owner(number)
            return _error(emitter,node,wanted,'format!("TypeError: {}.__round__() takes no keyword arguments",'+owner+')').code
        if len(arguments)>1:
            return fail(f'TypeError: __round__ expected at most 1 argument, got {len(arguments)}')
        digits = arguments[0] if arguments else Expression('()','none')

        def convert(part, raw, *, from_index=False):
            value = Expression(f'({raw}).clone()',part)
            if isinstance(part,EmptyType):
                return emitter.coerce(value,wanted,node)
            if _integer(part) or part=='none' and not from_index:
                return emit_values(emitter,node,(as_int(number),as_int(value)),wanted).code
            if not from_index:
                key = emitter.plan.index,id(node),part,'__index__',('explicit_round',method)
                site = sites(emitter.model).get(key)
                if site is not None:
                    setup, indexed = emit_slot(emitter,node,value,site)
                    code = project(indexed.kind,indexed.code,lambda kind,raw:convert(kind,raw,from_index=True))
                    return '{' + setup + code + '}'
            detail = "__index__ returned non-int (type {})" if from_index else "'{}' object cannot be interpreted as an integer"
            error = 'format!('+_string('TypeError: '+detail)+','+typename(value)+')'
            return _error(emitter,node,wanted,error).code

        return project(digits.kind,digits.code,convert)

    if method.receiver is not None:
        arguments = positional
        return round_value(method.receiver,callee)
    if not positional:
        return fail(f'TypeError: unbound method {method.owner}.__round__() needs an argument')
    receiver,*arguments = positional
    return project(receiver.kind,receiver.code,round_value)


def compare(operator, left, right, node):
    from .native_classes import ClassUnsupported

    a,b = left.kind,right.kind
    if not isinstance(a,RoundMethod) and not isinstance(b,RoundMethod):
        return None
    if not isinstance(operator,(ast.Is,ast.IsNot,ast.Eq,ast.NotEq)):
        return None
    both = isinstance(a,RoundMethod) and isinstance(b,RoundMethod)
    if both and a.receiver is not None and b.receiver is not None:
        raise ClassUnsupported(node,'comparing bound __round__ methods needs their runtime method and receiver identities',
                               proof='numeric bound-method identity')
    equal = both and a.receiver is None and b.receiver is None and a.owner==b.owner
    return str(not equal if isinstance(operator,(ast.IsNot,ast.NotEq)) else equal).lower()
