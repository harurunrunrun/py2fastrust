"""Direct ``sys.stdout.writelines`` and ``sys.stderr.writelines`` calls.

CPython's ``_IOBase.writelines`` iterates its argument and calls ``write`` for
each item, so items written before a non-string item stay written. Each item
uses the canonical text ``write`` lowering, which gives the same type check,
message and output buffering.
"""
from dataclasses import dataclass

STREAMS = {'stdout': 'write_text', 'stderr': 'write_error'}


@dataclass
class WritelinesSite:
    error: str | None = None
    element: object = None
    source_kind: object = None


def _sites(model):
    return model.__dict__.setdefault('stream_writelines_sites', {})


def binding_error(arguments, keywords):
    if keywords:return 'TypeError: _IOBase.writelines() takes no keyword arguments'
    if len(arguments) != 1:return f'TypeError: _IOBase.writelines() takes exactly one argument ({len(arguments)} given)'
    return None


def analyze(model, plan, node, stream, name, arguments, keywords, environment):
    from .native_classes import Cell, shape
    from .native_immediate_generators import GeneratorType
    if stream not in STREAMS or name != 'writelines':return None
    site = WritelinesSite(error=binding_error(arguments, keywords))
    _sites(model)[(plan.index, id(node))] = site
    if site.error is not None:
        model.exceptions.require(node)
        return model.cell(plan, node, 'none')
    source = arguments[0]
    if isinstance(shape(source), GeneratorType):
        site.source_kind = shape(source)
        site.element = model.generators.demand(plan, node, source, environment)
    else:
        identity = ('stream_writelines', plan.index, id(node))
        site.source_kind = model.iterators.source(plan, node, source, identity, environment=environment,
                                                  protocol_identity=identity)
        site.element = model.iterators.demand(plan, node, Cell(site.source_kind), environment)
    # A non-string item or a failing iteration raises after earlier writes.
    model.exceptions.require(node)
    return model.cell(plan, node, 'none')


def emit(emitter, node, stream, name, arguments, keywords, wanted):
    from .native import _string
    from .native_class_stdout import emit as emit_write
    from .native_classes import Expression
    from .native_immediate_generators import GeneratorType
    from .native_types import EmptyType
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if stream not in STREAMS or name != 'writelines' or site is None:return None
    if site.error is not None:
        return Expression(emitter.at('Err::<' + emitter.rust_type(wanted) + ',String>(' + _string(site.error) + '.to_owned())', node), wanted)
    identity = STREAMS[stream]

    def write(e, value):
        if isinstance(value.kind, EmptyType):return 'match ' + value.code + '{};'
        return 'let _=' + emit_write(e, node, identity, [value], [], 'int').code + ';'

    source = arguments[0]
    if isinstance(site.source_kind, GeneratorType):
        consumed = emitter.model.generators.consume(emitter, node, 'list', source, [], {}, 'none', append_item=write)
        body = consumed.code + ';'
    else:
        identity_key = ('stream_writelines', emitter.plan.index, id(node))
        iterator = emitter.model.iterators.construct(emitter, node, source, kind=site.source_kind,
                                                     protocol_identity=identity_key)
        before, iterator = emitter.capture(iterator)
        pulled = emitter.model.iterators.pull(emitter, node, iterator)
        item = emitter.fresh()
        body = before + 'while let Some(' + item + ')=(' + pulled.code + '){' + write(emitter, Expression(item, pulled.kind)) + '}'
    return Expression('{' + body + emitter.coerce(Expression('()', 'none'), wanted, node) + '}', wanted)
