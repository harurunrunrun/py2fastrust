"""Bind constant-key keyword dictionaries at their original call site."""

import ast
from dataclasses import dataclass
from itertools import groupby

from .call_semantics import Argument, CallArguments


FUNCTION_METADATA = object()


@dataclass
class LiteralCall:
    arguments: CallArguments
    evaluation: tuple
    duplicate: str | None = None
    invocation: object = None


def applies(node):
    return any(keyword.arg is None for keyword in node.keywords)


def _literal(node, keyword):
    from .native_classes import ClassUnsupported

    mapping = keyword.value
    if not isinstance(mapping, ast.Dict):
        raise ClassUnsupported(node, 'expanded keyword arguments require dynamic call lowering unless the mapping is a dictionary literal with constant string keys',
                               proof='statically known keyword mapping keys')
    members = []
    for key, value in zip(mapping.keys, mapping.values):
        if not isinstance(key, ast.Constant) or type(key.value) is not str:
            raise ClassUnsupported(key or mapping, 'expanded keyword dictionaries need constant string keys; dynamic keys and nested mapping expansions require runtime keyword binding',
                                   proof='statically known keyword mapping keys')
        members.append(Argument(value, key.value))
    return members


def _plan(node):
    from .native_classes import ClassUnsupported

    if any(isinstance(argument, ast.Starred) for argument in node.args):
        raise ClassUnsupported(node, 'combining starred positional expansion with expanded keyword mappings needs their shared call packing protocol',
                               proof='ordered positional and keyword expansion')
    positional = tuple(Argument(argument) for argument in node.args)
    evaluation = list(node.args)
    keywords = {}

    def merge(members):
        evaluation.extend(member.expression for member in members)
        # A literal first builds one dictionary. Overwriting its own key
        # changes the value while keeping the key's first insertion position.
        region = {member.name: member for member in members}
        for name, member in region.items():
            if name in keywords:
                return name
            keywords[name] = member
        return None

    for unpacked, group in groupby(node.keywords, key=lambda keyword: keyword.arg is None):
        if unpacked:
            for keyword in group:
                duplicate = merge(_literal(node, keyword))
                if duplicate is not None:
                    return LiteralCall(CallArguments(positional, ()), tuple(evaluation), duplicate)
        else:
            duplicate = merge([Argument(keyword.value, keyword.arg) for keyword in group])
            if duplicate is not None:
                return LiteralCall(CallArguments(positional, ()), tuple(evaluation), duplicate)
    return LiteralCall(CallArguments(positional, tuple(keywords.values())), tuple(evaluation))


def _duplicate_name(model, kind):
    from .native_aot_callables import function_kind
    from .native_bound_methods import BoundMethodTarget
    from .native_module_calls import BuiltinRef
    from .native_module_linking import ClassReferenceType
    from .native_type_objects import BuiltinClass
    from .references import BuiltinIdentity

    if isinstance(kind, ClassReferenceType):
        owner = model.class_namespaces.owners[kind.definition]
        return f'{owner.module_name}.{model.class_namespaces.qualname(owner)}'
    if isinstance(kind, BuiltinClass):
        return kind.name
    if not function_kind(kind):
        return None
    target = kind.targets[0] if len(kind.targets) == 1 else None
    if isinstance(target, BuiltinIdentity):
        return target.name
    if isinstance(target, BuiltinRef) and target.module in {'builtins', 'math', 'sys'}:
        return target.name if target.module == 'builtins' else target.module + '.' + target.name
    if isinstance(target, BoundMethodTarget):
        from .native_function_metadata import _value

        return _value(model, target.definition, '__module__') + '.' + _value(model, target.definition, '__qualname__')
    # Source functions may carry mutable functools.wraps metadata. Its
    # original fallback and captured replacement share the metadata reader.
    if kind.definitions and not (kind.methods or kind.builtins or kind.members):
        return FUNCTION_METADATA
    return None


def analyze(model, plan, node, environment, *, callee=None):
    from .native_abrupt_values import bottom, empty
    from .native_aot_callables import analyze_values, function_kind
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives

    if not hasattr(model, 'literal_keyword_call_sites'):
        from .native_callback_effects import register

        model.literal_keyword_call_sites = {}
        register(model, lambda caller, source: (caller.index, id(source)) in model.literal_keyword_call_sites)
    key = plan.index, id(node)
    if callee is None:
        callee = model.expression(plan, node.func, environment)
    if empty(callee):
        model.literal_keyword_call_sites[key] = LiteralCall(CallArguments((), ()), ())
        return bottom(model, plan, node)
    site = model.literal_keyword_call_sites[key] = _plan(node)
    values = {}
    for expression in site.evaluation:
        value = model.expression(plan, expression, environment)
        if empty(value):
            return bottom(model, plan, node)
        values[expression] = value
    if site.duplicate is not None:
        kind = shape(callee)
        if kind is None and not model.final:
            return model.cell(plan, node)
        if not all(_duplicate_name(model, branch) is not None for branch in alternatives(kind)):
            raise ClassUnsupported(node, 'this duplicate expanded keyword needs the current callable name for its binding error',
                                   types=(('callee', kind),), proof='proved callable identity for keyword merge errors')
        model.exceptions.require(node)
        return bottom(model, plan, node)
    call = site.arguments
    positional = [values[argument.expression] for argument in call.positional]
    keywords = [(argument.name, values[argument.expression]) for argument in call.keywords]
    site.invocation = analyze_values(model.callable_cells, plan, node, callee, call,
                                     positional, keywords, environment, identity=('literal_keyword_call',))
    kind = shape(callee)
    if (site.invocation.errors and all(function_kind(branch) and all(target in site.invocation.errors
            for target in branch.targets) for branch in alternatives(kind))):
        model.exceptions.require(node)
        return bottom(model, plan, node)
    return model.remember(plan, node, site.invocation.result)


def _duplicate(emitter, node, callee, wanted, keyword):
    from .native import _string
    from .native_class_builtins import _error
    from .native_classes import Expression
    from .native_function_metadata import text_code
    from .native_unions import project

    def branch(kind, code):
        name = _duplicate_name(emitter.model, kind)
        tail = _string(f"() got multiple values for keyword argument '{keyword}'")
        if name is not FUNCTION_METADATA:
            message = f'{_string("TypeError: " + name)}.to_owned()+{tail}'
        else:
            function = Expression(f'({code}).clone()', kind)
            module = text_code(emitter, '__module__', function)
            qualname = text_code(emitter, '__qualname__', function)
            template = _string('TypeError: {}{}{}{}')
            message = (f'{{let module={module};let name={qualname};'
                       'let (prefix, separator)=if module.as_str()=="builtins"{("","")}else{(module.as_str(),".")};'
                       f'format!({template},prefix,separator,name.as_str(),{tail})}}')
        return _error(emitter, node, wanted, message).code

    return project(callee.kind, callee.code, branch)


def emit(emitter, node, *, callee=None):
    from .native_aot_callables import emit_values
    from .native_classes import Expression
    from .native_types import EmptyType

    site = getattr(emitter.model, 'literal_keyword_call_sites', {}).get((emitter.plan.index, id(node)))
    if site is None:
        return None
    wanted = emitter.kind(node)
    setup, callee = emitter.capture(emitter.expression(node.func) if callee is None else callee)
    if isinstance(callee.kind, EmptyType):
        return Expression('{' + setup + emitter.coerce(callee, wanted, node) + '}', wanted)
    values = {}
    for expression in site.evaluation:
        before, value = emitter.capture(emitter.expression(expression))
        setup += before
        if isinstance(value.kind, EmptyType):
            return Expression('{' + setup + emitter.coerce(value, wanted, node) + '}', wanted)
        values[expression] = value
    if site.duplicate is not None:
        code = _duplicate(emitter, node, callee, wanted, site.duplicate)
    else:
        call = site.arguments
        positional = [values[argument.expression] for argument in call.positional]
        keywords = [(argument.name, values[argument.expression]) for argument in call.keywords]
        code = emit_values(emitter, node, site.invocation, callee, positional, keywords, wanted).code
    return Expression('{' + setup + code + '}', wanted)
