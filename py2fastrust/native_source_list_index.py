"""Capture and look up a list item using an original source __index__ slot."""
from .native_index_protocol import INTEGRAL, has_source_index
from .native_types import EmptyType, alternatives


def analyze(model, plan, node, owner, index, environment):
    from .native_classes import ClassUnsupported, Environment, domain, shape
    from .native_source_lengths import analyze_slot
    from .native_union_sequences import branches

    reads = model.__dict__.setdefault('source_list_index_reads', set())
    key = plan.index, id(node)
    reads.discard(key)
    owners = alternatives(shape(owner))
    choices = alternatives(shape(index))
    if not owners or not all(domain(kind) == 'list' for kind in owners):
        return None
    if not any(has_source_index(model, kind) for kind in choices):
        return None
    model.exceptions.require(node)
    joined = None
    for kind in choices:
        branch = Environment(environment)
        if has_source_index(model, kind):
            value = model.cell_for_kind(kind) if len(choices) > 1 else index
            site = analyze_slot(model, plan, node, value, branch, '__index__', identity='list_read')
            if site is None:
                raise ClassUnsupported(node, 'list indexing has no retained source __index__ slot binding',
                                       types=(('index', kind),), proof='source list index slot')
            returned = shape(site.callback.result)
            if any(part in {'bool', 'int_bool'} for part in alternatives(returned)):
                raise ClassUnsupported(node, 'source __index__ can return bool; Python accepts it with a DeprecationWarning and this warning protocol is not implemented',
                                       types=(('__index__ result', returned),), proof='source index return warning protocol')
        joined = branch if joined is None else model.join(joined, branch, node, 'source_list_index_choice')
    model.replace_environment(environment, joined)

    result = model.cell(plan, node)
    for item in branches(owner):
        if not model.namespace.contribute(result, item.args[0], node, force=True):
            model.contribute(result, item.args[0], node)
    reads.add(key)
    return model.remember(plan, node, result)


def emit(emitter, node, wanted):
    from .native import _string
    from .native_class_builtins import _error, _type_name
    from .native_classes import ClassUnsupported, Expression
    from .native_source_lengths import emit_slot, sites
    from .native_unions import project

    key = emitter.plan.index, id(node)
    if key not in getattr(emitter.model, 'source_list_index_reads', ()):
        return None
    before, owner = emitter.capture(emitter.expression(node.value))
    setup, index = emitter.capture(emitter.expression(node.slice))
    before += setup

    def load(kind, code, number, index_name=None):
        call = f'class_list_get(&({code}),&({number}))'
        if index_name is not None:
            message = _string(f"IndexError: cannot fit '{index_name}' into an index-sized integer")
            call += f'.map_err(|error|if error.starts_with("IndexError: cannot fit"){{{message}.to_owned()}}else{{error}})'
        result = Expression(emitter.at(call, node), kind.element)
        return emitter.coerce(result, wanted, node)

    def lookup(index_kind, index_code):
        value = Expression(f'({index_code}).clone()', index_kind)
        if isinstance(index_kind, EmptyType):
            return emitter.coerce(value, wanted, node)
        if index_kind in INTEGRAL:
            number = emitter.number(value)
            return project(owner.kind, owner.code, lambda kind, code: load(kind, code, number))
        if not has_source_index(emitter.model, index_kind):
            error = 'format!("TypeError: list indices must be integers or slices, not {}",' + _type_name(emitter, value, node) + ')'
            return _error(emitter, node, wanted, error).code
        site = sites(emitter.model).get((*key, index_kind, '__index__', 'list_read'))
        if site is None:
            raise ClassUnsupported(node, 'list indexing is missing its analyzed __index__ callback', proof='source list index effects')
        prefix, converted = emit_slot(emitter, node, value, site)
        name = emitter.model.classes[index_kind.name].node.name

        def checked(kind, code):
            item = Expression(f'({code}).clone()', kind)
            if isinstance(kind, EmptyType):
                return emitter.coerce(item, wanted, node)
            if kind == 'int':
                return project(owner.kind, owner.code, lambda owner_kind, owner_code: load(owner_kind, owner_code, item.code, name))
            if kind == 'wide':
                failure = _string(f"IndexError: cannot fit '{name}' into an index-sized integer")
                signed = emitter.at(f'({item.code}).to_i128().and_then(|n|isize::try_from(n).ok()).ok_or_else(||{failure}.to_owned())', node)
                number = f'({signed}) as NativeInt'
                return project(owner.kind, owner.code, lambda owner_kind, owner_code: load(owner_kind, owner_code, number, name))
            error = 'format!("TypeError: __index__ returned non-int (type {})",' + _type_name(emitter, item, node) + ')'
            return _error(emitter, node, wanted, error).code

        return '{' + prefix + project(converted.kind, converted.code, checked) + '}'

    return Expression('{' + before + project(index.kind, index.code, lookup) + '}', wanted)
