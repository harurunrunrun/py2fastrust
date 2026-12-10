"""Canonical character codes and integer radix output over captured native values."""
import ast

from .native_types import alternatives, union_type
from .references import BuiltinIdentity

NAMES = frozenset({'ord', 'chr', 'bin', 'oct', 'hex'})


def requires_frames(analysis):
    return any(BuiltinIdentity(name) in fact.identity.alternatives
               for scope in analysis.scopes.values() for fact in scope.calls.values() for name in NAMES)


def binding_error(name, count, keywords):
    if keywords:
        return f'TypeError: {name}() takes no keyword arguments'
    if count != 1:
        return f'TypeError: {name}() takes exactly one argument ({count} given)'
    return None


def analyze(model, plan, node, name, arguments, keywords, *, factory):
    from .native_classes import ClassUnsupported, domain, shape
    if binding_error(name, len(arguments), keywords):
        return factory('none')
    kind = shape(arguments[0])
    if kind is None and not model.final:
        return factory()
    results = []
    for choice in alternatives(kind):
        tag = domain(choice)
        if name != 'ord' and tag == 'object':
            raise ClassUnsupported(node, f'{name} on this object needs its __index__ special-method protocol; the native adapter currently accepts builtin integers and booleans',
                                   types=(('argument', choice),), proof='radix integer-index object protocol')
        accepted = tag in ({'str', 'bytes', 'bytearray'} if name == 'ord' else {'int', 'bool', 'int_bool'})
        results.append(('int' if name == 'ord' else 'str') if accepted else 'none')
    result = factory()
    model.contribute(result, model.cell_for_kind(union_type(*results)), node)
    return result


def emit_ascii_chr(emitter, node, callee):
    """Escape the checked code point before constructing a scalar-only Rust string."""
    from .native_classes import Expression, shape
    from .native_binding_places import CapturedBinding

    if isinstance(callee, CapturedBinding):
        return None

    def selected(call, name, captured_kind):
        key = emitter.plan.index, id(call)
        identity = BuiltinIdentity(name)
        if captured_kind is None:
            return emitter.model.character_builtin_calls.get(key) == identity
        return getattr(captured_kind, 'targets', ()) == (identity,)

    if len(node.args) != 1 or node.keywords or not selected(node, 'ascii', callee.kind if callee is not None else None):
        return None
    inner = node.args[0]
    if (not isinstance(inner, ast.Call) or len(inner.args) != 1 or inner.keywords
            or isinstance(inner.args[0], ast.Starred)):
        return None
    site = emitter.model.callable_cells.sites.get((emitter.plan.index, id(inner)))
    if not selected(inner, 'chr', shape(site.callee) if site is not None else None):
        return None
    operations = f'let _={callee.code};' if callee is not None else ''
    if site is not None:
        builtin = site.builtins.get(BuiltinIdentity('chr'))
        if builtin is None or builtin.error:
            return None
        operations += f'let _={emitter.expression(inner.func).code};'
    before, value = emitter.capture(emitter.expression(inner.args[0]))
    wanted = emitter.kind(node)
    result = emit(emitter, inner, 'chr', [value], (), wanted, ascii_repr=True)
    return Expression(f'{{{operations}{before}{result.code}}}', wanted)


def emit(emitter, node, name, arguments, keywords, wanted, *, ascii_repr=False):
    from .native import _string
    from .native_classes import Expression, domain
    from .native_class_builtins import _error, _type_name
    from .native_unions import project, union_kind
    error = binding_error(name, len(arguments), keywords)
    if error:
        return _error(emitter, node, wanted, _string(error) + '.to_owned()')

    def lower(kind, code):
        value = Expression(f'({code}).clone()', kind)
        tag = domain(kind)
        if name == 'ord':
            if tag not in {'str', 'bytes', 'bytearray'}:
                return _error(emitter, node, wanted,
                    'format!("TypeError: ord() expected string of length 1, but {} found",'
                    + _type_name(emitter, value, node) + ')').code
            before, value = emitter.capture(value)
            length = emitter.fresh()
            if tag=='bytearray':
                size=f'{value.code}.0.borrow().len()'
                ordinal=f'{value.code}.0.borrow()[0] as usize'
            elif tag == 'bytes':
                size = f'{value.code}.len()'
                ordinal = f'{value.code}[0] as usize'
            else:
                size = f'{value.code}.chars().count()'
                ordinal = f'{value.code}.chars().next().unwrap() as usize'
            fail = _error(emitter, node, wanted,
                'format!("TypeError: ord() expected a character, but string of length {} found",' + length + ')').code
            success = emitter.coerce(Expression(f'class_from_usize({ordinal})', 'int'), wanted, node)
            if tag == 'str':
                fast = emitter.coerce(Expression(f'class_from_usize({value.code}.as_bytes()[0] as usize)', 'int'), wanted, node)
                body = f'if {value.code}.byte_len()==1{{{fast}}}else{{let {length}={size};if {length}==1{{{success}}}else{{{fail}}}}}'
            else:
                body = f'let {length}={size};if {length}==1{{{success}}}else{{{fail}}}'
            return '{' + before + body + '}'
        if tag == 'wide' and name in {'bin', 'oct', 'hex'}:
            prefix = {'bin': '0b', 'oct': '0o', 'hex': '0x'}[name]
            base = {'bin': 2, 'oct': 8, 'hex': 16}[name]
            before, held = emitter.capture(value)
            rendered = (f'NativeText::from(format!("{{}}{prefix}{{}}",if {held.code}.is_negative(){{"-"}}else{{""}},'
                        f'{held.code}.unsigned_radix({base},false)))')
            return '{' + before + emitter.coerce(Expression(rendered, 'str'), wanted, node) + '}'
        if tag not in {'int', 'bool', 'int_bool'}:
            return _error(emitter, node, wanted,
                'format!("TypeError: \'{}\' object cannot be interpreted as an integer",'
                + _type_name(emitter, value, node) + ')').code
        before, number = emitter.capture(Expression(emitter.number(value), 'int'))
        if name == 'chr':
            # CPython 3.14 reports every out-of-range integer as ValueError.
            wide = f'{number.code}.to_i128()' if emitter.model.integer == 'bigint' else f'Some({number.code} as i128)'
            point, character = emitter.fresh(), emitter.fresh()
            outside = _error(emitter, node, wanted, '"ValueError: chr() arg not in range(0x110000)".to_owned()').code
            if ascii_repr:
                emitter.model.format_ascii_codepoint_required = True
                text = emitter.coerce(Expression(f'NativeText::from(native_format_ascii_codepoint({point} as u32))', 'str'), wanted, node)
                return ('{' + before + f'match {wide}.filter(|{point}|(0..=0x10FFFF).contains({point}))'
                        + f'{{None=>{outside},Some({point})=>{text}}}}}')
            surrogate = _error(emitter, node, wanted, '"NotImplementedError: native text cannot hold a lone surrogate code point from chr()".to_owned()').code
            text = emitter.coerce(Expression(f'NativeText::from({character}.to_string())', 'str'), wanted, node)
            return ('{' + before + f'match {wide}.filter(|{point}|(0..=0x10FFFF).contains({point})){{None=>{outside},Some({point})=>'
                    + f'match char::from_u32({point} as u32){{Some({character})=>{text},None=>{surrogate}}}}}}}')
        prefix = {'bin': '0b', 'oct': '0o', 'hex': '0x'}[name]
        base = {'bin': 2, 'oct': 8, 'hex': 16}[name]
        if emitter.model.integer == 'bigint':
            negative = f'{number.code}.is_negative()'
            digits = f'{number.code}.unsigned_radix({base},false)'
        else:
            negative = f'{number.code}<0'
            digits = 'format!("{:' + {'bin': 'b', 'oct': 'o', 'hex': 'x'}[name] + '}",' + number.code + '.unsigned_abs())'
        rendered = f'NativeText::from(format!("{{}}{prefix}{{}}",if {negative}{{"-"}}else{{""}},{digits}))'
        return '{' + before + emitter.coerce(Expression(rendered, 'str'), wanted, node) + '}'

    value = arguments[0]
    return Expression(project(value.kind, value.code, lower) if union_kind(value.kind) else lower(value.kind, value.code), wanted)
