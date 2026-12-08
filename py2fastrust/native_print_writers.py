"""print(..., file=writer) for source instances with a ``write`` method (Python/bltinmodule.c).

print writes each argument's str() through ``file.write``, writing ``sep``
between arguments and ``end`` last, one call per piece, and calls
``file.flush()`` when ``flush`` is true. The write results are ignored.
"""
from dataclasses import dataclass


@dataclass
class WriterSite:
    kind: object
    write: tuple
    flush: tuple | None


def _sites(model):
    if not hasattr(model, 'print_writer_sites'):model.print_writer_sites = {}
    return model.print_writer_sites


def writer_kind(kind):
    from .native_classes import InstanceType
    return isinstance(kind, InstanceType)


def analyze(model, plan, node, file, flush, environment):
    from .native_classes import shape, Cell, ClassUnsupported, Environment
    from .native_instance_calls import defines_slot, slot_member
    from .native_aot_callables import analyze_values
    from .call_semantics import Argument, CallArguments
    kind = shape(file)
    if not writer_kind(kind):return
    members = {}
    for slot in ('write', 'flush') if flush else ('write',):
        if not defines_slot(model, kind, slot):
            raise ClassUnsupported(node, 'this print file object has no source ' + slot + ' method; the AttributeError path for print writers is not implemented',
                                   types=(('file', kind),), proof='print file writer protocol')
        member = slot_member(model, kind, slot, node)
        arguments = [file, Cell('str')] if slot == 'write' else [file]
        inside = Environment(environment)
        callback = analyze_values(model.callable_cells, plan, node, member.function_cell, CallArguments(tuple(Argument(node) for _ in arguments), ()),
                                  arguments, [], inside, identity=('print_writer', slot, kind))
        model.replace_environment(environment, inside)
        members[slot] = (member, callback)
    _sites(model)[(plan.index, id(node))] = WriterSite(kind, members['write'], members.get('flush'))


def emit(emitter, node, file, arguments, sep, end, flush):
    """Statements printing ``arguments`` through the writer ``file``; sep/end are str Expressions or None."""
    from .native_classes import Expression, shape
    from .native_module_linking import ClassReferenceType
    from .native_class_binding_contexts import CapturedClassContext
    from .native_aot_callables import emit_values
    site = _sites(emitter.model)[(emitter.plan.index, id(node))]
    owner = emitter.fresh()
    lines = ['let ' + owner + '=(' + file.code + ').clone();']

    def call(slot, text):
        member, callback = site.write if slot == 'write' else site.flush
        reference = emitter.fresh()
        setup = 'let ' + reference + '={' + owner + '.borrow().class_definition.clone()};'
        context = Expression(reference, ClassReferenceType(member.owner.index))
        before, function = emitter.capture(emitter.model.class_namespaces.emit_get(emitter, node, context, member))
        values = [Expression(owner + '.clone()', site.kind)] + ([text] if text is not None else [])
        outcome = emit_values(emitter, node, callback, function, values, [], shape(callback.result),
                              captured_class_context=CapturedClassContext(member, context))
        return '{' + setup + before + 'let _=' + outcome.code + ';}'

    def literal(text):
        return Expression('NativeText::from(' + text + '.to_owned())', 'str')
    separator = literal('" "') if sep is None else Expression('(' + sep.code + ').clone()', 'str')
    ending = literal('"\\n"') if end is None else Expression('(' + end.code + ').clone()', 'str')
    for index, value in enumerate(arguments):
        if index:lines.append(call('write', separator))
        if value.kind == 'str':text = Expression('(' + value.code + ').clone()', 'str')
        else:
            rendered = emitter.fresh()
            lines.append('let ' + rendered + '=NativeText::from(' + emitter.show(value, node) + ');')
            text = Expression(rendered, 'str')
        lines.append(call('write', text))
    lines.append(call('write', ending))
    if flush is not None and site.flush is not None:
        lines.append('if ' + emitter.truth(flush) + '{' + call('flush', None) + '}')
    return '{' + ''.join(lines) + '}'
