"""Read typed metadata from the existing native exception record."""
from dataclasses import dataclass


@dataclass(frozen=True)
class CaughtException:
    site: int
    names: frozenset | None
    _native_caught_exception = True
    _native_reference_cloneable = True

    @property
    def _native_kind_tag(self):
        return 'caught_exception_' + str(self.site)


def _records(model, caught):
    from .native_classes import shape
    from .native_types import TupleType
    from .native_exception_groups import is_group
    from .native_special_exceptions import possible_names
    for record in model.exceptions.records:
        if is_group(record.owner):continue
        if caught.names is not None and not possible_names(record).intersection(caught.names):
            continue
        kinds = tuple(shape(argument) for argument in record.arguments)
        if None not in kinds:
            yield record, TupleType(kinds)


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import shape
    from .native_exception_values import ExceptionValue
    from .native_types import TupleType, alternatives, union_type
    kinds = alternatives(shape(receiver))
    if not all(isinstance(kind, (CaughtException, ExceptionValue)) for kind in kinds):
        return None
    key=plan.index,id(node)
    stop_values=model.__dict__.setdefault('native_stop_iteration_value_sites',set())if node.attr=='value'else None
    if stop_values is not None:stop_values.discard(key)
    if stop_values is not None and all(_stop_value_type(kind)for kind in kinds):
        stop_values.add(key)
        model.__dict__.setdefault('native_exception_metadata_sites',set()).add(key)
        result=model.cell(plan,node)
        for kind in kinds:
            if isinstance(kind,CaughtException):
                model.native_caught_exception_args=True
                values=['none',*(layout.fields[0]for _,layout in _records(model,kind)if layout.fields)]
            else:
                values=[shape(kind.record.arguments[0])if kind.record.arguments else 'none']
            for value in values:
                if value is not None:model.contribute(result,model.cell_for_kind(value),node)
        return result
    if node.attr not in {'args', '__suppress_context__'}:
        return _analyze_field(model, plan, node, kinds)
    model.__dict__.setdefault('native_exception_metadata_sites', set()).add((plan.index, id(node)))
    if node.attr == '__suppress_context__':
        return model.cell(plan, node, 'bool')
    arguments = []
    from .native_exception_groups import is_group
    from .native_special_exceptions import argument_layouts
    for kind in kinds:
        if (isinstance(kind,CaughtException) and (kind.names is None or 'ExceptionGroup' in kind.names)
                or isinstance(kind,ExceptionValue) and is_group(kind.record.owner)):
            model.__dict__.setdefault('native_group_args_demands',{})[(plan.index,id(node))]=node
        if isinstance(kind, CaughtException):
            model.native_caught_exception_args = True
            arguments.extend((TupleType(()), TupleType(('str',))))
            arguments.extend(option for record, layout in _records(model, kind) for option in argument_layouts(record, layout))
        else:
            fields = tuple(shape(argument) for argument in kind.record.arguments)
            if None not in fields:
                arguments.extend(argument_layouts(kind.record, TupleType(fields)))
    result = model.cell(plan, node)
    if arguments:
        model.contribute(result, model.cell_for_kind(union_type(*arguments)), node)
    return result


def emit_attribute(emitter, node, wanted):
    from .native_classes import Expression, shape
    from .native_exception_values import ExceptionValue
    from .native_types import TupleType, alternatives
    from .native_unions import project, union_kind
    if (emitter.plan.index, id(node)) not in getattr(emitter.model, 'native_exception_metadata_sites', ()):
        return None
    setup, receiver = emitter.capture(emitter.expression(node.value))

    def read(kind, code):
        if (emitter.plan.index,id(node))in getattr(emitter.model,'native_stop_iteration_value_sites',()):
            return _stop_value(emitter,node,kind,code,wanted)
        if isinstance(kind, CaughtException):
            if node.attr == 'args':
                return _caught_args(emitter, node, kind, code, wanted)
            if node.attr != '__suppress_context__':
                return _caught_field(emitter, node, kind, code, wanted)
            return (f'({code}).origin.as_ref().and_then(|origin|'
                    f'origin.borrow().as_ref().map(|value|value.suppress_context)).unwrap_or(({code}).suppress_context)')
        if node.attr == '__suppress_context__':
            flag = emitter.fresh()
            return (f'{{let {flag}=({code}).trace.borrow().as_ref().is_some_and(|value|value.suppress_context);'
                    f'{flag}}}')
        if node.attr != 'args':
            return _field(emitter, node, kind.record, f'({code}).payload', wanted)
        args = TupleType(tuple(shape(argument) for argument in kind.record.arguments))
        from .native_special_exceptions import emit_args
        return emit_args(emitter, node, kind.record, f'({code}).payload', args, wanted)

    result = (project(receiver.kind, receiver.code, read) if union_kind(receiver.kind)
              else read(receiver.kind, receiver.code))
    return Expression('{' + setup + result + '}', wanted)


def _stop_value_type(kind):
    if isinstance(kind,CaughtException):return kind.names==frozenset({'StopIteration'})
    return kind.record.owner.name=='StopIteration'and kind.record.owner.ordinal is None


def _stop_value(emitter,node,kind,code,wanted):
    from .native_classes import Expression,shape

    none=Expression('()','none')
    if not isinstance(kind,CaughtException):
        arguments=kind.record.arguments
        value=Expression(f'({code}).payload.args.0.clone()',shape(arguments[0]))if arguments else none
        return emitter.coerce(value,wanted,node)
    default=emitter.coerce(none,wanted,node)
    payload,held=emitter.fresh(),emitter.fresh()
    arms=[]
    for record,layout in _records(emitter.model,kind):
        if not layout.fields:continue
        stored=Expression(f'{held}.args.0.clone()',layout.fields[0])
        value=emitter.coerce(stored,wanted,node)
        arms.append(f'if let Some({held})={payload}.class_any().downcast_ref::<ClassExceptionPayload{record.index}>(){{{value}}}')
    if not arms:return default
    found='else '.join([*arms,'{'+default+'}'])
    return f'match &({code}).payload{{Some({payload})=>{{{found}}},None=>{default}}}'


def _field_owner(record):
    return None if record.initializer is None or record.initializer.error else record.initializer.owner


def _analyze_field(model, plan, node, kinds):
    from .native_classes import ClassUnsupported, shape
    from .native_types import EMPTY
    from .native_user_exceptions import state_layout
    name = model.resolved_name(plan, node)
    layouts = getattr(model, 'user_exception_layouts', {})
    from .native_special_exceptions import field_kinds
    from .native_types import TupleType
    candidates = []
    specialized = []
    for kind in kinds:
        if isinstance(kind, CaughtException):
            candidates.extend(layout for owner, layout in layouts.items()
                              if kind.names is None or owner.name in kind.names)
            model.native_caught_exception_args = True
            for record, raw in _records(model, kind):
                specialized.extend(field_kinds(model, record, raw, name))
        else:
            layout = TupleType(tuple(shape(argument) for argument in kind.record.arguments))
            specialized.extend(field_kinds(model, kind.record, layout, name))
            owner = state_layout(model, kind.record.owner)
            if owner is not None:
                candidates.append(owner)
    owners = [owner for owner in candidates if name in owner.exception_fields]
    if not owners and not specialized:
        if candidates and not name.startswith('__'):
            raise ClassUnsupported(node, 'this source exception class does not declare a typed field named '+repr(node.attr),
                                   proof='source exception initializer field layout')
        return None
    model.__dict__.setdefault('native_exception_metadata_sites', set()).add((plan.index, id(node)))
    result = model.cell(plan, node)
    known = [field.cell for owner in owners if (field := owner.fields.get(name)) is not None
             and shape(field.cell) is not None]
    for kind in specialized:
        if kind is not None:
            known.append(model.cell_for_kind(kind))
    if model.final and not known:
        model.contribute(result, model.cell_for_kind(EMPTY), node)
    for value in known:
        model.contribute(result, value, node)
    return result


def _missing_field(emitter, node, class_name, wanted):
    from .native import _string
    message = _string("AttributeError: '{}' object has no attribute " + repr(node.attr))
    return emitter.at(f'Err::<{emitter.rust_type(wanted)},String>(format!({message},{class_name}))', node)


def _field(emitter, node, record, payload, wanted):
    from .native import _string
    from .native_classes import Expression, shape
    from .native_special_exceptions import emit_field
    from .native_types import TupleType
    layout = TupleType(tuple(shape(argument) for argument in record.arguments))
    special = emit_field(emitter, node, record, payload, layout, wanted)
    if special is not None:
        return special
    owner = _field_owner(record)
    name = emitter.model.resolved_name(emitter.plan, node)
    if owner is None or name not in owner.fields:
        return _missing_field(emitter, node, _string(record.owner.name), wanted)
    index = list(owner.fields).index(name)
    loaded = emitter.at(f'class_get_{owner.index}_{index}(&({payload}).state)', node)
    return emitter.coerce(Expression(loaded, shape(owner.fields[name].cell)), wanted, node)


def _caught_field(emitter, node, caught, code, wanted):
    payload, instance = emitter.fresh(), emitter.fresh()
    name = emitter.model.resolved_name(emitter.plan, node)
    arms = []
    from .native_special_exceptions import field_kinds
    for record, layout in _records(emitter.model, caught):
        owner = _field_owner(record)
        if (owner is not None and name in owner.fields) or field_kinds(emitter.model, record, layout, name):
            test = f'{payload}.class_any().downcast_ref::<ClassExceptionPayload{record.index}>()'
            value = _field(emitter, node, record, instance, wanted)
            arms.append(f'if let Some({instance})={test}{{{value}}}')
    if arms:
        absent = _missing_field(emitter, node, payload+'.class_name()', wanted)
        lookup = 'else '.join([*arms, '{'+absent+'}'])
        missing = _missing_field(emitter, node, f'({code}).message.split(\':\').next().unwrap_or("Exception")', wanted)
        return f'match &({code}).payload{{Some({payload})=>{{{lookup}}},None=>{{{missing}}}}}'
    return _missing_field(emitter, node, f'({code}).message.split(\':\').next().unwrap_or("Exception")', wanted)


def _caught_args(emitter, node, caught, code, wanted):
    from .native_classes import Expression
    from .native_types import TupleSequenceType, TupleType
    payload, args, message = (emitter.fresh() for _ in range(3))
    arms = []
    records = list(_records(emitter.model, caught))
    empty = ('NativeTuple::from_vec(Vec::new())' if isinstance(wanted, TupleSequenceType)
             else emitter.coerce(Expression('()', TupleType(())), wanted, node))
    for record, layout in records:
        rust = f'ClassExceptionPayload{record.index}'
        if layout.fields:
            exists = f'{payload}.class_any().downcast_ref::<{rust}>()'
            from .native_special_exceptions import emit_args
            coerced = emit_args(emitter, node, record, args, layout, wanted)
            arms.append(f'if let Some({args})={exists}{{{coerced}}}')
        else:
            arms.append(f'if {payload}.class_any().is::<{rust}>(){{{empty}}}')
    simple_error = (f'format!("NotImplementedError: native {{}} does not retain typed args",'
                    f'({code}).message.split(\':\').next().unwrap_or("exception"))')
    unavailable = emitter.at(f'Err::<{emitter.rust_type(wanted)},String>({simple_error})', node)
    if arms:
        from_payload = 'else '.join([*arms, '{' + unavailable + '}'])
    else:
        from_payload = unavailable
    text = emitter.coerce(Expression(f'(NativeText::from({message}.to_owned()),)', TupleType(('str',))),
                          wanted, node)
    # String-backed native errors have one message argument for these ordinary
    # classes. Specialized exceptions may need additional typed inputs.
    simple_classes = ('ArithmeticError', 'AttributeError', 'BufferError', 'EOFError',
                      'FloatingPointError', 'IndexError', 'NameError', 'NotImplementedError',
                      'OverflowError', 'RecursionError', 'RuntimeError', 'TypeError', 'UnboundLocalError',
                      'ValueError', 'ZeroDivisionError')
    matched = '|'.join('"' + name + '"' for name in simple_classes)
    fallback = (f'match ({code}).message.split_once(": "){{'
                f'Some(({matched},{message}))=>{text},'
                f'Some(_)=>{unavailable},None=>{empty}}}')
    pattern = f'Some({payload})' if records else 'Some(_)'
    return f'match &({code}).payload{{{pattern}=>{{{from_payload}}},None=>{{{fallback}}}}}'


def show(value):
    return ('class_exception_caught_text(&(' + value.code + '))')


def runtime(model):
    if not getattr(model, 'native_caught_exceptions_used', False):
        return ''
    return '''
fn class_exception_caught_text(error:&NativeError)->String {
    match &error.payload {
        Some(payload) => payload.class_str(),
        None => error.message.split_once(": ").map_or_else(String::new, |(_, text)| text.to_owned()),
    }
}
'''
