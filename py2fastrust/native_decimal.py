"""Native decimal arithmetic with Python's canonical default context."""

import ast
from dataclasses import dataclass
from importlib.resources import files

from .native_types import alternatives

_INTEGER = frozenset(('int', 'bool', 'int_bool', 'wide'))
_BINARY = {ast.Add: 0, ast.Sub: 1, ast.Mult: 2}
_COMPARE = {ast.Eq: 0, ast.NotEq: 1, ast.Lt: 2, ast.LtE: 3, ast.Gt: 4, ast.GtE: 5}


@dataclass(frozen=True)
class DecimalKind:
    _native_kind_tag = 'decimal'
    _native_python_type_name = 'Decimal'
    _native_immutable_value = True


DECIMAL = DecimalKind()
_NUMBERS = _INTEGER | {DECIMAL}


@dataclass
class Constructor:
    result: object
    value: str | int | None
    error: str | None = None


class DecimalAdapter:
    NAMES = frozenset({'Decimal'})
    TYPES = NAMES

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported, shape
        from .native_types import EMPTY
        if len(positional) + len(keywords) > 2:
            count = len(positional) + len(keywords)
            return Constructor(factory(EMPTY), None, f'TypeError: function takes at most 2 arguments ({count} given)')
        values = dict(zip(('value','context'), positional))
        key = 0 if positional else None
        for name, value in keywords:
            if name not in ('value','context'):
                return Constructor(factory(EMPTY), None, f'TypeError: this function got an unexpected keyword argument {name!r}')
            if name in values:
                return Constructor(factory(EMPTY), None, f"TypeError: argument for function given by name ({name!r}) and position ({1 if name == 'value' else 2})")
            values[name] = value
            if name == 'value':key = name
        context = shape(values['context']) if 'context' in values else 'none'
        value = shape(values['value']) if 'value' in values else 'int'
        if (context is None or value is None) and not model.final:return Constructor(factory(), key)
        if context != 'none':
            raise ClassUnsupported(node, 'Decimal context arguments need native mutable precision and trap controls; '
                                   'only the default context is implemented', proof='default decimal context')
        if any(kind not in _NUMBERS | {'str','none','bytes'} for kind in alternatives(value)):
            raise ClassUnsupported(node, 'Decimal construction supports integer, text and Decimal values; '
                                   'this argument needs a different decimal conversion protocol',
                                   types=(('value',value),), proof='native decimal conversion')
        model.native_decimal_used = True
        return Constructor(factory(DECIMAL), key)

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native import _string
        from .native_class_builtins import _error, _type_name
        from .native_classes import Expression, shape
        from .native_unions import project, union_kind
        if record.error:
            return _error(emitter, node, shape(record.result), _string(record.error)+'.to_owned()')
        if record.value is None:
            return Expression('NativeDecimal::from_int(Int::exact_small(0))',DECIMAL)
        value = positional[record.value] if isinstance(record.value,int) else dict(keywords)[record.value]

        def construct(kind, code):
            item = Expression(code,kind)
            if kind == 'str':
                return emitter.at('NativeDecimal::parse(('+code+').as_str())',node)
            if kind in _NUMBERS:return _number(emitter,item)
            name = _type_name(emitter,item,node)
            return _error(emitter,node,DECIMAL,f'format!("TypeError: conversion from {{}} to Decimal is not supported",{name})').code

        code = project(value.kind,value.code,construct) if union_kind(value.kind) else construct(value.kind,value.code)
        return Expression(code,DECIMAL)


def _number(emitter, value):
    if value.kind == DECIMAL:return '('+value.code+').clone()'
    if value.kind == 'wide':
        from .native_wide_ints import promote
        number = promote(emitter,value)
    else:
        number = emitter.number(value)
        if emitter.model.integer != 'bigint':
            number = f'Int::exact_small(({number}) as i128)'
    return 'NativeDecimal::from_int('+number+')'


def analyze_binary(model, plan, node, operator, left, right, *, identity):
    from .native_classes import ClassUnsupported, shape
    a,b = alternatives(shape(left)), alternatives(shape(right))
    if DECIMAL not in a and DECIMAL not in b:return None
    if (None in a or None in b) and not model.final:return model.cell(plan,node,identity=identity)
    if type(operator) not in _BINARY or not all(kind in _NUMBERS for kind in (*a,*b)) or (a != (DECIMAL,) and b != (DECIMAL,)):
        raise ClassUnsupported(node, 'native Decimal arithmetic implements addition, subtraction and multiplication '
                               'of a Decimal and a Decimal or builtin integer',
                               types=(('left',shape(left)),('right',shape(right))), proof='default-context decimal arithmetic')
    return model.cell(plan,node,DECIMAL,identity=identity)


def emit_binary(emitter, operator, left, right, node, wanted):
    from .native_classes import Expression
    from .native_unions import project, union_kind
    if wanted != DECIMAL:return None

    def calculate(left_kind,left_code):
        def run(right_kind,right_code):
            first = _number(emitter,Expression(left_code,left_kind))
            second = _number(emitter,Expression(right_code,right_kind))
            return emitter.at(f'({first}).binary(&({second}),{_BINARY[type(operator)]})',node)
        return project(right.kind,right.code,run) if union_kind(right.kind) else run(right.kind,right.code)

    code = project(left.kind,left.code,calculate) if union_kind(left.kind) else calculate(left.kind,left.code)
    return Expression(code,DECIMAL)


def compare(emitter, operator, left, right, node):
    from .native_classes import ClassUnsupported
    if DECIMAL not in (left.kind,right.kind):return None
    if type(operator) not in _COMPARE or left.kind not in _NUMBERS or right.kind not in _NUMBERS:
        raise ClassUnsupported(node, 'this Decimal comparison needs a native comparison or identity protocol; '
                               'Decimal and builtin integer numeric comparisons are implemented',
                               types=(('left',left.kind),('right',right.kind)), proof='native Decimal comparison')
    first,second = _number(emitter,left),_number(emitter,right)
    return emitter.at(f'({first}).compare(&({second}),{_COMPARE[type(operator)]})',node)


def runtime(model):
    if not getattr(model,'native_decimal_used',False):return ''
    source = files('py2fastrust').joinpath('runtime','native_decimal.rs').read_text(encoding='utf-8')
    digit = 'value'
    if model.string_mode == 'unicode':
        digit = ("if value.is_ascii(){value}else{"
                 "Int::decimal_digit(value).map_or(value,|digit|(b'0'+digit as u8) as char)}")
    return source + '\nfn decimal_source_digit(value:char)->char{' + digit + '}'
