"""Complex construction and typed real, imag, conjugate and magnitude members.

``complex()``, ``complex(x)`` and ``complex(x, y)`` with int, bool or float
arguments (``complex(z)`` also with a complex value) build a binary64
complex value; arguments are converted in source order with float()'s
overflow error. ``z.real`` and ``z.imag`` are floats and ``z.conjugate()``
negates the imaginary part. String and complex-pair arguments keep the
positioned diagnostic.
"""
import ast

NUMBERS = frozenset({'int', 'bool', 'int_bool', 'float'})


def _absolute_binding_error(node):
    if node.keywords:
        return 'TypeError: wrapper __abs__() takes no keyword arguments'
    if node.args:
        return f'TypeError: expected 0 arguments, got {len(node.args)}'
    return None


def _sites(model):
    if not hasattr(model, 'complex_value_sites'):model.complex_value_sites = {}
    return model.complex_value_sites


def analyze_call(model, plan, node, environment):
    from .native_classes import ClassUnsupported, shape, domain
    from .references import BuiltinIdentity
    function = node.func
    if isinstance(function, ast.Attribute) and function.attr == '__abs__':
        key = plan.index, id(node)
        _sites(model).pop(key, None)
        if not any(isinstance(arg, ast.Starred) for arg in node.args) and all(
                keyword.arg is not None for keyword in node.keywords):
            receiver = model.expression(plan, function.value, environment)
            kind = shape(receiver)
            if kind is None and not model.final:
                return model.cell(plan, node)
            if kind == 'complex':
                for arg in (*node.args, *(keyword.value for keyword in node.keywords)):
                    model.expression(plan, arg, environment)
                _sites(model)[key] = 'absolute'
                model.complex_values_required = True
                if _absolute_binding_error(node):
                    from .native_types import EMPTY
                    model.exceptions.require(node)
                    return model.cell(plan, node, EMPTY)
                return model.cell(plan, node, 'float')
    if isinstance(function, ast.Attribute) and function.attr == 'conjugate' and not node.args and not node.keywords:
        receiver = model.expression(plan, function.value, environment)
        tag = domain(shape(receiver))
        if tag is None and not model.final:return model.cell(plan, node)
        if tag != 'complex':return None
        _sites(model)[(plan.index, id(node))] = 'conjugate'
        model.complex_values_required = True
        return model.cell(plan, node, 'complex')
    if not isinstance(function, ast.Name) or model.builtin_identity(plan, function, environment) != BuiltinIdentity('complex'):return None
    if node.keywords or len(node.args) > 2 or any(isinstance(argument, ast.Starred) for argument in node.args):
        raise ClassUnsupported(node, 'this complex() call needs keyword, string or starred argument handling; complex() with up to two numeric positional arguments is implemented', proof='complex constructor signature')
    for index, argument in enumerate(node.args):
        tag = domain(shape(model.expression(plan, argument, environment)))
        if tag is None and not model.final:return model.cell(plan, node)
        allowed = NUMBERS | ({'complex'} if len(node.args) == 1 else set())
        if tag not in allowed:
            raise ClassUnsupported(argument, 'complex() argument of this type needs string parsing, complex-pair arithmetic or the TypeError path; numeric arguments are implemented', types=(('argument ' + str(index + 1), shape(model.expression(plan, argument, environment))),), proof='complex constructor argument')
    _sites(model)[(plan.index, id(node))] = 'construct'
    model.complex_values_required = True
    return model.cell(plan, node, 'complex')


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import shape, domain
    if node.attr not in ('real', 'imag') or domain(shape(receiver)) != 'complex':return None
    _sites(model)[(plan.index, id(node))] = node.attr
    return model.cell(plan, node, 'float')


def _float(emitter, value, node):
    from .native_float_constructor import frame_value
    if value.kind == 'float':return emitter.scalar(value).code
    return frame_value(emitter, value, node)


def emit_call(emitter, node):
    from .native_classes import Expression
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site == 'absolute':
        from .native import _string
        from .native_class_builtins import _error
        from .native_complex_literals import absolute

        value = emitter.expression(node.func.value)
        wanted = emitter.kind(node)
        error = _absolute_binding_error(node)
        if error is None:
            return absolute(emitter, value, node, wanted)
        effects = [value, *(emitter.expression(arg) for arg in node.args),
                   *(emitter.expression(keyword.value) for keyword in node.keywords)]
        setup = ''.join('let _=' + item.code + ';' for item in effects)
        failed = _error(emitter, node, wanted, _string(error) + '.to_owned()')
        return Expression('{' + setup + failed.code + '}', wanted)
    if site == 'conjugate':
        before, value = emitter.capture(emitter.expression(node.func.value))
        temp = emitter.fresh()
        return Expression('{' + before + 'let ' + temp + '=' + value.code + ';NativeComplex{real:' + temp + '.real,imag:-' + temp + '.imag}}', 'complex')
    if site != 'construct':return None
    setup, parts = '', []
    for argument in node.args:
        before, value = emitter.capture(emitter.expression(argument))
        setup += before
        if value.kind == 'complex':
            return Expression('{' + setup + value.code + '}', 'complex')
        name = emitter.fresh()
        setup += 'let ' + name + ':f64=' + _float(emitter, value, argument) + ';'
        parts.append(name)
    real = parts[0] if parts else '0.0'
    imag = parts[1] if len(parts) > 1 else '0.0'
    return Expression('{' + setup + 'NativeComplex{real:' + real + ',imag:' + imag + '}}', 'complex')


def emit_attribute(emitter, node):
    from .native_classes import Expression
    from .native_float_identity import wrap
    attr = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if attr not in ('real', 'imag'):return None
    before, value = emitter.capture(emitter.expression(node.value))
    return Expression('{' + before + wrap(emitter, '(' + value.code + ').' + attr, node) + '}', 'float')
