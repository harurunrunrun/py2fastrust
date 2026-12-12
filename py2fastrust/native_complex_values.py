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
    if not node.keywords and len(node.args) == 1 and isinstance(node.args[0], ast.Starred):
        return _analyze_expanded(model, plan, node, environment)
    if node.keywords or len(node.args) > 2 or any(isinstance(argument, ast.Starred) for argument in node.args):
        raise ClassUnsupported(node, 'this complex() call needs keyword, string or starred argument handling; complex() with up to two numeric positional arguments is implemented', proof='complex constructor signature')
    from .native_types import EmptyType
    for index, argument in enumerate(node.args):
        kind = shape(model.expression(plan, argument, environment))
        tag = domain(kind)
        # An element with no producer yet (EmptyType) is provisional until the final pass.
        if (tag is None or isinstance(kind, EmptyType)) and not model.final:return model.cell(plan, node)
        allowed = NUMBERS | ({'complex'} if len(node.args) == 1 else set())
        if tag not in allowed:
            raise ClassUnsupported(argument, 'complex() argument of this type needs string parsing, complex-pair arithmetic or the TypeError path; numeric arguments are implemented', types=(('argument ' + str(index + 1), shape(model.expression(plan, argument, environment))),), proof='complex constructor argument')
    _sites(model)[(plan.index, id(node))] = 'construct'
    model.complex_values_required = True
    return model.cell(plan, node, 'complex')


def _analyze_expanded(model, plan, node, environment):
    """complex(*values): the iterable is exhausted first, then 0-2 numbers bind."""
    from .native_classes import Cell, ClassUnsupported, shape, domain
    from .native_types import EmptyType, alternatives
    starred = node.args[0]
    value = model.expression(plan, starred.value, environment)
    if shape(value) is None and not model.final:return model.cell(plan, node)
    from .native_immediate_generators import GeneratorType
    if isinstance(shape(value), GeneratorType):
        source = shape(value)
        element = shape(model.generators.demand(plan, node, value, environment))
    else:
        source = model.iterators.source(plan, starred, value, ('complex_expanded', id(node)), environment=environment)
        element = shape(model.iterators.demand(plan, starred, Cell(source), environment))
    if element is None and not model.final:return model.cell(plan, node)
    kinds = [kind for kind in alternatives(element) if not isinstance(kind, EmptyType)]
    if any(domain(kind) not in NUMBERS for kind in kinds):
        raise ClassUnsupported(node, 'expanded complex() arguments of this type need string parsing, complex-pair arithmetic or the TypeError path; numeric items are implemented',
                               types=(('item', element),), proof='complex constructor argument')
    _sites(model)[(plan.index, id(node))] = ('expanded', source)
    model.complex_values_required = True
    model.exceptions.require(node)
    return model.cell(plan, node, 'complex')


def _emit_expanded(emitter, node, source):
    from .native_classes import Expression
    from .native_types import EmptyType
    from .native_immediate_generators import GeneratorType
    starred = node.args[0]
    parts, item = emitter.fresh(), emitter.fresh()

    def push(e, value):
        if isinstance(value.kind, EmptyType):return 'match ' + value.code + '{};'
        from .native_unions import project
        converted = project(value.kind, value.code, lambda kind, code: _float(e, Expression(code, kind), starred))
        return parts + '.push(' + converted + ');'

    before, value = emitter.capture(emitter.expression(starred.value))
    collect = 'let mut ' + parts + ':Vec<f64>=Vec::new();' + before
    if isinstance(source, GeneratorType):
        consumed = emitter.model.generators.consume(emitter, node, 'list', value, [], {}, 'none', append_item=push)
        collect += consumed.code + ';'
    else:
        iterator = emitter.model.iterators.construct(emitter, starred, value, kind=source)
        setup, iterator = emitter.capture(iterator)
        pulled = emitter.model.iterators.pull(emitter, starred, iterator)
        collect += setup + 'while let Some(' + item + ')=(' + pulled.code + '){' + push(emitter, Expression(item, pulled.kind)) + '}'
    failed = emitter.at('Err::<NativeComplex,String>(format!("TypeError: complex() takes at most 2 arguments ({} given)",' + parts + '.len()))', node)
    result = ('match ' + parts + '.len(){0=>NativeComplex{real:0.0,imag:0.0},1=>NativeComplex{real:' + parts + '[0],imag:0.0},'
              '2=>NativeComplex{real:' + parts + '[0],imag:' + parts + '[1]},_=>' + failed + '}')
    return Expression('{' + collect + result + '}', 'complex')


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
    if isinstance(site, tuple) and site[0] == 'expanded':return _emit_expanded(emitter, node, site[1])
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
