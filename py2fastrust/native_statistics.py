"""Selected standard statistics functions over native typed iterables."""
from dataclasses import dataclass


@dataclass
class MedianCall:
    result: object
    source: object = None
    error: str | None = None


def _binding(positional, keywords):
    for name in keywords:
        if name != 'data':
            return None, f"TypeError: median_low() got an unexpected keyword argument {name!r}"
    if positional and 'data' in keywords:
        return None, "TypeError: median_low() got multiple values for argument 'data'"
    if len(positional) > 1:
        return None, f"TypeError: median_low() takes 1 positional argument but {len(positional)} were given"
    if not positional and 'data' not in keywords:
        return None, "TypeError: median_low() missing 1 required positional argument: 'data'"
    return (positional[0] if positional else keywords['data']), None


class StatisticsAdapter:
    NAMES = frozenset({'median_low'})
    EAGER_ARGUMENTS = {'median_low': frozenset({0})}
    EAGER_KEYWORDS = {'median_low': frozenset({'data'})}
    EXCEPTION_BASES = {'statistics.StatisticsError': 'ValueError'}

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import Cell
        from .native_class_sorting import _analyze
        from .native_types import EMPTY

        data, error = _binding(positional, dict(keywords))
        model.exceptions.require(node)
        if error:
            return MedianCall(factory(EMPTY), error=error)
        sorting = _analyze(model, plan, node, data, Cell('none'), environment, method=False)
        return MedianCall(sorting.element, sorting)

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native_classes import Expression, shape
        from .native_class_builtins import _error
        from .native_class_calls import entry_result
        from .native_class_sorting import prepare_sorted_values
        from .native import _string

        wanted = shape(record.result)
        if record.error:
            return _error(emitter, node, wanted, _string(record.error) + '.to_owned()')
        data, _ = _binding(positional, dict(keywords))
        setup, values, element = prepare_sorted_values(emitter, node, data, {}, record.source)
        # Moving the selected field retains aliases and needs no result list.
        result = (f'{values}.len().checked_sub(1).map(|last|{values}.swap_remove(last / 2))'
                  '.ok_or_else(||"statistics.StatisticsError: no median for empty data".to_owned())')
        body = setup + 'Ok(' + emitter.at(result, node) + ')'
        if entry_result(emitter.model, emitter.plan):
            code = f'(||->Result<{emitter.rust_type(element)},NativeError>{{{body}}})()?'
        else:
            code = '(async{' + body + '}).await?'
        return Expression(code, element)
