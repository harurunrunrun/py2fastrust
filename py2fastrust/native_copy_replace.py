"""Canonical copy.replace for finite, generated NamedTuple records."""

from dataclasses import dataclass

from .native_types import EMPTY, EmptyType, ListType, NamedTupleType, TupleSequenceType, TupleType, alternatives


@dataclass
class Replacement:
    result: object
    branches: dict | None = None
    error: str | None = None


def analyze(model, plan, node, positional, keywords, factory):
    from .native_classes import Cell, ClassUnsupported, shape
    from .native_named_tuple_helpers import replacement_error, replacement_fields
    from .native_named_tuples import Record

    if len(positional) != 1:
        message = ("replace() missing 1 required positional argument: 'obj'" if not positional else
                   f'replace() takes 1 positional argument but {len(positional)} were given')
        model.exceptions.require(node)
        return Replacement(factory(EMPTY),error='TypeError: '+message)
    source = shape(positional[0])
    result = factory()
    branches = {}
    if source is None and not model.final:
        return Replacement(result,branches)
    names = [name for name,_ in keywords]
    for part in alternatives(source):
        if isinstance(part, EmptyType):
            model.contribute(result,model.cell_for_kind(EMPTY),node)
            continue
        if isinstance(part, NamedTupleType):
            record = part.record
            if isinstance(record, Record) and any(model.class_namespaces.lookup(record.owner,name) is not None
                                                   for name in ('__class__','__replace__')):
                raise ClassUnsupported(node,'copy.replace() of this NamedTuple requires its overridden __class__ or __replace__ lookup',
                                       types=(('object',part),),proof='unchanged NamedTuple replacement slot')
            error = replacement_error(record,names)
            branches[part] = error
            if error is None:
                receiver = model.cell_for_kind(part)
                fields = replacement_fields(record,receiver.root().args,keywords)
                for field, value in zip(record.cells,fields):
                    model.contribute(field,value,node)
                model.contribute(result,Cell(record.tag,record.cells),node)
                continue
        elif (part in {'none','int','bool','int_bool','float','str','bytes','complex','range','wide'}
              or isinstance(part,(ListType,TupleSequenceType)) or type(part) is TupleType
              or getattr(getattr(part,'record',None),'flavor',None) in {'dict','set'}):
            branches[part] = 'missing'
        else:
            raise ClassUnsupported(node,'copy.replace() requires the type-level __replace__ protocol; its typed adapter supports generated NamedTuple records',
                                   types=(('object',part),),proof='proved copy.replace replacement slot')
        model.exceptions.require(node)
    if not branches or all(error is not None for error in branches.values()):
        model.contribute(result,model.cell_for_kind(EMPTY),node)
    return Replacement(result,branches)


def emit(emitter, node, site, positional, keywords):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_classes import Expression, shape
    from .native_named_tuple_helpers import replace_value
    from .native_unions import project

    wanted = shape(site.result)
    if site.error:
        return _error(emitter,node,wanted,_string(site.error)+'.to_owned()')
    setup, original = emitter.capture(positional[0])

    def replace(kind, code):
        value = Expression(code,kind)
        if isinstance(kind,EmptyType):
            return emitter.coerce(value,wanted,node)
        error = site.branches[kind]
        if error is None:
            return emitter.coerce(replace_value(emitter,node,value,keywords),wanted,node)
        if error == 'missing':
            name = _type_name(emitter,value,node)
            message = 'format!("TypeError: replace() does not support {} objects",'+name+')'
        else:
            message = _string(error)+'.to_owned()'
        return _error(emitter,node,wanted,message).code

    return Expression('{' + setup + f'let _=&{original.code};' + project(original.kind,original.code,replace) + '}',wanted)
