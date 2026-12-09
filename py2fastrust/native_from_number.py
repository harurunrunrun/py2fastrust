"""Typed numeric-only conversions for float.from_number and complex.from_number."""

import ast

from .references import BuiltinIdentity


def _sites(model):
    if not hasattr(model, 'from_number_sites'):
        model.from_number_sites = {}
    return model.from_number_sites


def analyze(model, plan, node, environment):
    from .native_classes import Cell, ClassUnsupported, InstanceType, shape
    from .native_numeric_slots import analyze_values_for, applies
    from .native_types import alternatives

    method = node.func
    if not isinstance(method, ast.Attribute) or method.attr != 'from_number':
        return None
    owner = method.value
    if not isinstance(owner, ast.Name) or owner.id not in {'float', 'complex'}:
        return None
    target = owner.id
    if model.builtin_identity(plan, owner, environment) != BuiltinIdentity(target):
        return None
    if any(isinstance(arg, ast.Starred) for arg in node.args) or any(kw.arg is None for kw in node.keywords):
        raise ClassUnsupported(node, f'{target}.from_number() argument expansion is not implemented',
                               proof='numeric-only constructor signature')
    values = [model.expression(plan, arg, environment) for arg in node.args]
    for keyword in node.keywords:
        model.expression(plan, keyword.value, environment)
    error = None
    slot = None
    if node.keywords:
        error = f'TypeError: {target}.from_number() takes no keyword arguments'
    elif len(values) != 1:
        error = f'TypeError: {target}.from_number() takes exactly one argument ({len(values)} given)'
    else:
        source = shape(values[0])
        if source is None and not model.final:
            return model.cell(plan, node)
        if isinstance(source, InstanceType):
            if target == 'complex' and applies(model, 'complex', source):
                slot = 'complex'
            elif applies(model, 'float', source):
                slot = 'float'
            if slot is not None:
                analyze_values_for(model, plan, node, slot, values[0], [], environment, factory=Cell)
        elif any(isinstance(kind, InstanceType) for kind in alternatives(source)):
            raise ClassUnsupported(node, f'{target}.from_number() needs numeric special-method dispatch across these source instance alternatives',
                                   types=(('argument', source),), proof='numeric-only conversion slots')
    _sites(model)[(plan.index, id(node))] = (target, error, slot)
    if target == 'complex':
        model.complex_values_required = True
    return model.cell(plan, node, target)


def emit(emitter, node):
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_complex_values import NUMBERS
    from .native_float_constructor import frame_value
    from .native_float_identity import wrap
    from .native_numeric_slots import emit_values_for
    from .native_unions import project, union_kind

    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site is None:
        return None
    target, error, slot = site
    rust = emitter.rust_type(target)
    if error is not None:
        arguments = [*node.args, *(kw.value for kw in node.keywords)]
        setup = ''.join('let _=' + emitter.expression(arg).code + ';' for arg in arguments)
        result = emitter.at(f'Err::<{rust},String>("{error}".to_owned())', node)
        return Expression('{' + setup + result + '}', target)

    setup, value = emitter.capture(emitter.expression(node.args[0]))
    if slot is not None:
        outcome = emit_values_for(emitter, node, value, [], slot)
        before, value = emitter.capture(outcome)
        setup += before

    def convert(kind, code):
        if kind == target:
            return '(' + code + ').clone()'
        current = Expression(code, kind)
        if kind in NUMBERS:
            number = emitter.scalar(current).code if kind == 'float' else frame_value(emitter, current, node)
            if target == 'complex':
                return 'NativeComplex{real:' + number + ',imag:0.0}'
            return wrap(emitter, number, node)
        name = _type_name(emitter, current, node)
        return emitter.at(f'Err::<{rust},String>(format!("TypeError: must be real number, not {{}}",{name}))', node)

    result = project(value.kind, value.code, convert) if union_kind(value.kind) else convert(value.kind, value.code)
    return Expression('{' + setup + result + '}', target)
