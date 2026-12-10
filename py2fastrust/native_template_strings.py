"""Typed TemplateStr and Interpolation values over the original CPython AST."""
import ast
from dataclasses import dataclass

from .native_types import TupleType, alternatives, tuple_code


@dataclass(eq=False)
class TemplateRecord:
    index: int
    strings: tuple[str, ...]
    parts: tuple
    values: tuple
    emitted: bool = False


@dataclass(frozen=True)
class TemplateType:
    record: TemplateRecord

    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_template_string = True
    _native_python_type_name = 'string.templatelib.Template'

    @property
    def _native_kind_tag(self):
        return 'template_string_' + str(self.record.index)

    @property
    def rust(self):
        return 'ClassTemplate_' + str(self.record.index)

    @property
    def interpolations(self):
        return tuple(InterpolationType(self.record, index) for index in range(len(self.record.parts)))

    @property
    def _native_owned_kinds(self):
        return self.interpolations


@dataclass(frozen=True)
class InterpolationType:
    record: TemplateRecord
    position: int

    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_template_string = True
    _native_python_type_name = 'string.templatelib.Interpolation'

    @property
    def _native_kind_tag(self):
        return 'interpolation_' + str(self.record.index) + '_' + str(self.position)

    @property
    def rust(self):
        return 'ClassInterpolation_' + str(self.record.index) + '_' + str(self.position)

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return (shape(self.record.values[self.position]),)


def _parts(node):
    strings, parts = [''], []
    for item in node.values:
        if isinstance(item, ast.Interpolation):
            parts.append(item)
            strings.append('')
        else:
            strings[-1] += item.value
    return tuple(strings), tuple(parts)


def _inputs(parts):
    for index, part in enumerate(parts):
        yield index, part.value, False
        if part.format_spec is not None:
            yield index, part.format_spec, True


def analyze(model, plan, node, environment):
    from .native_abrupt_values import bottom, empty
    from .native_classes import Cell

    records = model.__dict__.setdefault('template_literals', {})
    abrupt = model.__dict__.setdefault('abrupt_templates', {})
    key = (plan.index, id(node))
    abrupt.pop(key, None)
    strings, parts = _parts(node)
    values = []
    for count, (_, child, spec) in enumerate(_inputs(parts), start=1):
        value = model.expression(plan, child, environment)
        if empty(value):
            abrupt[key] = count
            return bottom(model, plan, node)
        if not spec:
            values.append(value)
    record = records.get(key)
    if record is None:
        record = records[key] = TemplateRecord(len(records), strings, parts, tuple(Cell() for _ in values))
    for target, source in zip(record.values, values):
        model.namespace.contribute(target, source, node, force=True)
    return model.cell(plan, node, TemplateType(record))


def _text(value):
    from .native import _string
    return 'NativeText::from(' + _string(value) + ')'


def emit(emitter, node, wanted):
    from .native_classes import Expression, shape

    model = emitter.model
    key = (emitter.plan.index, id(node))
    count = getattr(model, 'abrupt_templates', {}).get(key)
    if count is not None:
        from itertools import islice
        code = ''
        for _, child, _ in islice(_inputs(_parts(node)[1]), count):
            before, value = emitter.capture(emitter.expression(child))
            code += before
        return Expression('{' + code + emitter.coerce(value, wanted, node) + '}', wanted)

    record = model.template_literals[key]
    record.emitted = True
    kind = TemplateType(record)
    setup, interpolations = '', []
    for part, item, cell in zip(record.parts, kind.interpolations, record.values):
        before, value = emitter.capture(emitter.expression(part.value))
        setup += before
        stored = emitter.coerce(value, shape(cell), part.value)
        spec = _text('')
        if part.format_spec is not None:
            before, spec = emitter.capture(emitter.expression(part.format_spec))
            setup += before
            spec = emitter.coerce(spec, 'str', part.format_spec)
        interpolations.append('Rc::new(' + item.rust + '{value:' + stored + ',format_spec:' + spec + '})')
    body = 'Rc::new(' + kind.rust + '{interpolations:' + tuple_code(interpolations) + '})'
    return emitter.encoded('{' + setup + body + '}', kind, wanted, node)


def _attribute_cell(model, kind, name):
    from .native_classes import Cell

    if isinstance(kind, TemplateType):
        if name == 'strings':
            return model.cell_for_kind(TupleType(('str',) * len(kind.record.strings)))
        if name == 'values':
            return Cell('tuple', kind.record.values)
        if name == 'interpolations':
            return model.cell_for_kind(TupleType(kind.interpolations))
    elif isinstance(kind, InterpolationType):
        if name == 'value':
            return kind.record.values[kind.position]
        if name in {'expression', 'format_spec'}:
            return Cell('str')
        if name == 'conversion':
            return Cell('none' if kind.record.parts[kind.position].conversion < 0 else 'str')
    return None


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import ClassUnsupported, shape

    kind = shape(receiver)
    types = alternatives(kind)
    if not any(getattr(part, '_native_template_string', False) for part in types):
        return None
    result = model.cell(plan, node, identity='template_attribute')
    for part in types:
        value = _attribute_cell(model, part, node.attr)
        if value is None:
            raise ClassUnsupported(node, f'this template attribute {node.attr!r} needs a registered Template or Interpolation member',
                                   types=(('receiver', part),), proof='native template metadata')
        model.namespace.contribute(result, value, node, force=True)
    return model.remember(plan, node, result)


def _read(kind, code, name):
    if isinstance(kind, TemplateType):
        if name == 'strings':
            return tuple_code(_text(text) for text in kind.record.strings)
        if name == 'values':
            return tuple_code(f'({code}).interpolations.{index}.value.clone()' for index, _ in enumerate(kind.record.parts))
        return f'({code}).interpolations.clone()'
    if name in {'value', 'format_spec'}:
        return f'({code}).{name}.clone()'
    part = kind.record.parts[kind.position]
    if name == 'expression':
        return _text(part.str)
    return '()' if part.conversion < 0 else _text(chr(part.conversion))


def emit_attribute(emitter, node, owner, wanted):
    from .native_classes import Expression, shape
    from .native_unions import project

    if not all(getattr(part, '_native_template_string', False) for part in alternatives(owner.kind)):
        return None
    setup, owner = emitter.capture(owner)

    def read(kind, code):
        raw = shape(_attribute_cell(emitter.model, kind, node.attr))
        return emitter.coerce(Expression(_read(kind, code, node.attr), raw), wanted, node)

    return Expression('{' + setup + project(owner.kind, owner.code, read) + '}', wanted)


def comparison(operator, left, right):
    if not all(getattr(value.kind, '_native_template_string', False) for value in (left, right)):
        return None
    if not isinstance(operator, (ast.Eq, ast.NotEq, ast.Is, ast.IsNot)):
        return None
    equal = f'Rc::ptr_eq(&({left.code}),&({right.code}))' if left.kind == right.kind else 'false'
    return '!(' + equal + ')' if isinstance(operator, (ast.NotEq, ast.IsNot)) else equal


def validate(model):
    from .native_class_identity_demand import children
    from .native_classes import ClassUnsupported, shape

    for record in getattr(model, 'template_literals', {}).values():
        for cell, part in zip(record.values, record.parts):
            model.storage(cell, part.value)
            pending, seen = [shape(cell)], set()
            while pending:
                kind = pending.pop()
                if kind in seen:
                    continue
                if getattr(kind, '_native_template_string', False) and kind.record is record:
                    raise ClassUnsupported(part.value, 'this template payload can retain its own template or interpolation; cycle-aware template storage is not implemented',
                                           proof='acyclic template payload ownership')
                seen.add(kind)
                pending.extend(children(kind))


def runtime(model, emitter):
    from .native_classes import shape

    pieces = []
    for record in getattr(model, 'template_literals', {}).values():
        if not record.emitted:
            continue
        kind = TemplateType(record)
        for part, cell in zip(kind.interpolations, record.values):
            pieces.append('struct ' + part.rust + '{value:' + emitter.rust_type(shape(cell)) + ',format_spec:NativeText}')
        stored = emitter.rust_type(TupleType(kind.interpolations))
        pieces.append('struct ' + kind.rust + '{interpolations:' + stored + '}')
    return '\n'.join(pieces)
