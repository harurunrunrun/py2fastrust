"""Typed frame adapters for math.fsum and math.nextafter."""
from dataclasses import dataclass
from importlib.resources import files

from .native_types import EmptyType, alternatives

NAMES = frozenset({'fsum', 'nextafter'})


@dataclass(frozen=True)
class AccuracyCall:
    result: object
    iterator: object = None
    error: str | None = None


def _binding_error(name, positional, keywords):
    count = len(positional)
    if name == 'fsum':
        if keywords:
            return 'TypeError: math.fsum() takes no keyword arguments'
        if count != 1:
            return f'TypeError: math.fsum() takes exactly one argument ({count} given)'
        return None
    if count != 2:
        return f'TypeError: nextafter() takes exactly 2 positional arguments ({count} given)'
    for keyword, _ in keywords:
        if keyword != 'steps':
            return f"TypeError: nextafter() got an unexpected keyword argument '{keyword}'"
    return None


def analyze(model, plan, node, name, positional, keywords, environment, factory):
    from .native_classes import Cell, ClassUnsupported, shape
    from .native_math_calls import _index_kind, _real_kind

    error = _binding_error(name, positional, keywords)
    if error:
        return AccuracyCall(factory('float'), error=error)

    iterator = None
    if name == 'fsum':
        iterator = model.iterators.source(plan, node, positional[0], ('math_fsum',), environment=environment)
        item = model.iterators.demand(plan, node, Cell(iterator), environment)
        checks = ((item, _real_kind, 'iterable item', '__float__/__index__'),)
    else:
        checks = [(value, _real_kind, label, '__float__/__index__')
                  for value, label in zip(positional, ('x', 'y'))]
        if keywords:
            checks.append((keywords[0][1], _index_kind, 'steps', '__index__'))

    for value, accepts_kind, label, protocol in checks:
        kind = shape(value)
        if kind is None and not model.final:
            return AccuracyCall(factory(), iterator)
        if not all(isinstance(choice, EmptyType) or accepts_kind(choice) for choice in alternatives(kind)):
            raise ClassUnsupported(node, f'math.{name} {label} requires an unsupported {protocol} conversion',
                                   types=((label, kind),), proof=f'math.{name} argument protocol')
    model.math_accuracy_functions = getattr(model, 'math_accuracy_functions', set()) | {name}
    return AccuracyCall(factory('float'), iterator)


def _real_value(emitter, value, node):
    from .native_math_calls import _real
    return _real(emitter, value, node, 'sqrt')


def _steps(emitter, value, node):
    from .native_classes import Expression, _string
    from .native_math_calls import _index
    from .native_unions import project, union_kind

    if value is None or value.kind == 'none':
        return 'None'
    if union_kind(value.kind):
        return project(value.kind, value.code,
                       lambda kind, code: _steps(emitter, Expression('('+code+').clone()', kind), node))
    number = _index(emitter, value, node)
    error = _string('ValueError: steps must be a non-negative integer')
    saved = emitter.fresh()
    if emitter.model.integer == 'bigint':
        negative = saved + '.is_negative()'
        clamped = saved + '.to_i128().map_or(u64::MAX, |n| n.min(u64::MAX as i128) as u64)'
    else:
        negative = saved + '<0'
        clamped = 'u64::try_from(' + saved + ').unwrap_or(u64::MAX)'
    checked = emitter.at('Err::<Option<u64>,String>(' + error + '.to_owned())', node)
    return '{let ' + saved + '=' + number + ';if ' + negative + '{' + checked + '}else{Some(' + clamped + ')}}'


def emit(emitter, node, name, record, positional, keywords):
    from .native_classes import Expression, _string
    from .native_float_identity import wrap

    if record.error:
        raw = emitter.at('Err::<f64,String>(' + _string(record.error) + '.to_owned())', node)
        return Expression(wrap(emitter, raw, node), 'float')

    if name == 'fsum':
        registry = emitter.model.iterators
        code, cursor = emitter.capture(registry.construct(emitter, node, positional[0], kind=record.iterator))
        pulled = registry.pull(emitter, node, cursor)
        state, item = emitter.fresh(), emitter.fresh()
        if isinstance(pulled.kind, EmptyType):
            update = 'match ' + item + '{}'
        else:
            real = _real_value(emitter, Expression(item, pulled.kind), node)
            update = emitter.at('math_fsum_push(&mut ' + state + ',' + real + ').map_err(str::to_owned)', node) + ';'
        code += ('let mut ' + state + '=MathFsum::default();while let Some(' + item + ')=(' + pulled.code + '){'
                 + update + '}')
        calculation = emitter.at('math_fsum_finish(' + state + ').map_err(str::to_owned)', node)
    else:
        x, y = emitter.fresh(), emitter.fresh()
        code = ('let ' + x + '=' + _real_value(emitter, positional[0], node) + ';let ' + y + '='
                + _real_value(emitter, positional[1], node) + ';')
        steps = _steps(emitter, keywords.get('steps'), node)
        calculation = 'math_nextafter(' + x + ',' + y + ',' + steps + ')'
    return Expression('{' + code + wrap(emitter, calculation, node) + '}', 'float')


def runtime(model):
    active = getattr(model, 'math_accuracy_functions', ())
    wanted = set()
    if 'fsum' in active:
        wanted.update(('MathFsum', 'math_fsum_push', 'math_fsum_finish'))
    if 'nextafter' in active:
        wanted.add('math_nextafter')
    return shared_runtime(wanted) if wanted else ''


def shared_runtime(names):
    from .rust_pruning import select_named_rust_items

    source = files('py2fastrust').joinpath('runtime', 'math_accuracy.rs').read_text(encoding='utf-8')
    return select_named_rust_items(source, names)
