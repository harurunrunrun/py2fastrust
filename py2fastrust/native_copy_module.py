"""Typed shallow and deep copies for supported builtin values (Lib/copy.py, 3.14).

Immutable values (int, bool, float, None, str, bytes) are returned as they are.
copy.copy of a list builds a new list holding the same element objects.
copy.deepcopy keeps a memo keyed by object identity, as CPython does, so a list
reached twice inside the copied structure is copied once and stays shared in
the result, and a self-reference stays a self-reference. Tuples are copied
field by field. Other containers and objects remain positioned diagnostics.
Shallow list iterator copies snapshot the position and keep the list handle.
Shallow zip copies keep the original input iterators and strict flag.
"""
from .native_types import ListType, TupleType, TupleSequenceType, alternatives

NAMES = frozenset({'copy', 'deepcopy'})
IMMUTABLE = frozenset({'int', 'bool', 'int_bool', 'float', 'none', 'str', 'bytes'})


def _cursor_copy_kind(kind):
    from .native_class_iterators import iterator_kind
    from .native_classes import shape
    if not iterator_kind(kind):
        return None
    record = kind.record
    if record.operation == 'zip':
        return 'zip'
    if record.operation == 'source' and isinstance(shape(record.source), ListType):
        return 'list'
    return None


def _supported(kind, deep):
    from .native_unions import union_kind
    if kind in IMMUTABLE:
        return True
    if not deep and _cursor_copy_kind(kind) is not None:
        return True
    if union_kind(kind):
        return all(part in IMMUTABLE or (not deep and _cursor_copy_kind(part) is not None) for part in alternatives(kind))
    if isinstance(kind, TupleType):
        return all(_supported(field, deep) for field in kind.fields)
    if isinstance(kind, TupleSequenceType):
        return _supported(kind.element, deep)
    if isinstance(kind, ListType):
        return not deep or _supported(kind.element, deep)
    return False


class CopyAdapter:
    NAMES = NAMES

    @staticmethod
    def analyze(model, plan, node, identity, call_arguments, arguments, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported, shape
        if keywords or len(arguments) != 1:
            raise ClassUnsupported(node, f'copy.{identity.name}() with a memo or keyword arguments is not implemented; the one-argument form is',
                                   proof='copy module argument binding')
        result = factory()
        kind = shape(arguments[0])
        if identity.name == 'copy':
            copied = _analyze_copy_slot(model, plan, node, arguments[0], environment, result)
            if copied is not None:return copied
        mapped = _analyze_mapping(model, plan, node, identity.name, arguments[0], factory)
        if mapped is not None:return mapped
        model.contribute(result, arguments[0], node)
        if model.final and kind is not None and not _supported(kind, identity.name == 'deepcopy'):
            raise ClassUnsupported(node, f'copy.{identity.name}() of this value needs its __reduce_ex__/__deepcopy__ protocol; this value has no registered copy adapter',
                                   types=(('value', kind),), proof='copy module reduction protocol')
        from types import SimpleNamespace
        return SimpleNamespace(result=result)

    @staticmethod
    def emit(emitter, node, identity, record, arguments, keywords):
        from .native_classes import Expression, ClassUnsupported
        value = arguments[0]
        wanted = emitter.kind(node)
        before, source = emitter.capture(value)
        slots = getattr(record, 'slots', None)
        if slots:return _emit_copy_slot(emitter, node, record, before, source, wanted)
        if getattr(record, 'mapping', None) is not None:return _emit_mapping(emitter, node, identity.name, record, before, source, wanted)
        if identity.name == 'copy':
            code = _shallow(emitter, node, source.kind, source.code)
        else:
            memo = emitter.fresh()
            code = ('{let mut ' + memo + ':std::collections::HashMap<usize,Box<dyn std::any::Any>>=std::collections::HashMap::new();'
                    + _deep(emitter, node, source.kind, source.code, memo) + '}')
        if code is None:
            raise ClassUnsupported(node, 'this copied value has no builtin list/tuple storage representation', proof='copy module storage')
        return Expression(emitter.coerce(Expression('{' + before + code + '}', source.kind), wanted, node), wanted)


def _analyze_copy_slot(model, plan, node, value, environment, result):
    """copy.copy(x) returns type(x).__copy__(x) when the class defines it."""
    from types import SimpleNamespace
    from .native_classes import shape, InstanceType, ClassUnsupported, Environment
    from .native_instance_calls import defines_slot, slot_member
    from .call_semantics import Argument, CallArguments
    from .native_aot_callables import analyze_values
    choices = alternatives(shape(value))
    if not any(isinstance(choice, InstanceType) and defines_slot(model, choice, '__copy__') for choice in choices):return None
    if not all(isinstance(choice, InstanceType) and defines_slot(model, choice, '__copy__') for choice in choices):
        raise ClassUnsupported(node, 'copy.copy of a union mixing __copy__ instances with other values needs the reduction protocol for the others', types=(('value', shape(value)),), proof='copy module reduction protocol')
    slots = {}
    joined = None
    for choice in choices:
        member = slot_member(model, choice, '__copy__', node)
        inside = Environment(environment)
        receiver = model.cell_for_kind(choice) if len(choices) > 1 else value
        site = analyze_values(model.callable_cells, plan, node, member.function_cell, CallArguments((Argument(node),), ()), [receiver], [], inside,
                              identity=('copy_slot', choice))
        model.contribute(result, site.result, node)
        slots[choice] = (member, site)
        joined = inside if joined is None else model.join(joined, inside, node, 'copy_slot')
    model.replace_environment(environment, joined)
    return SimpleNamespace(result=result, slots=slots)


def _emit_copy_slot(emitter, node, record, before, source, wanted):
    from .native_classes import Expression
    from .native_module_linking import ClassReferenceType
    from .native_class_binding_contexts import CapturedClassContext
    from .native_aot_callables import emit_values
    from .native_unions import project, union_kind

    def branch(kind, code):
        member, site = record.slots[kind]
        reference = emitter.fresh()
        setup = 'let ' + reference + '={(' + code + ').borrow().class_definition.clone()};'
        context = Expression(reference, ClassReferenceType(member.owner.index))
        more, function = emitter.capture(emitter.model.class_namespaces.emit_get(emitter, node, context, member))
        outcome = emit_values(emitter, node, site, function, [Expression('(' + code + ').clone()', kind)], [], wanted,
                              captured_class_context=CapturedClassContext(member, context))
        return '{' + setup + more + outcome.code + '}'
    code = project(source.kind, source.code, branch) if union_kind(source.kind) else branch(source.kind, source.code)
    return Expression('{' + before + code + '}', wanted)


def _analyze_mapping(model, plan, node, name, value, factory):
    """copy.copy(dict/set) is dict.copy/set.copy; deepcopy of immutable entries rebuilds by insertion.

    _deepcopy_dict inserts deepcopy(key): deepcopy(value) into a new dict in
    order; a set has no deepcopy dispatch entry, so __reduce_ex__ rebuilds it
    as set(list(x)), adding each element in iteration order.
    """
    from types import SimpleNamespace
    from .native_classes import shape, ClassUnsupported
    from .native_class_mappings import mapping_kind
    kind = shape(value)
    if not mapping_kind(kind):return None
    record = kind.record
    if record.flavor not in ('dict', 'set'):
        raise ClassUnsupported(node, 'copy.' + name + '() of a ' + record.flavor + ' needs its class-specific copy/reduce protocol; dict and set are implemented', proof='copy module reduction protocol')
    if name == 'deepcopy':
        for part in (shape(record.key), shape(record.value) if record.category == 'dict' else 'none'):
            if part is not None and not _supported(part, True):
                raise ClassUnsupported(node, 'copy.deepcopy() of this mapping copies mutable entries; only immutable keys and values are implemented', types=(('entry', part),), proof='copy module reduction protocol')
    target = model.mappings.record(plan, node, record.category, 'copy')
    target.source = value
    model.mappings.contribute_key(target, record.key, node)
    if record.category == 'dict':model.contribute(target.value, record.value, node)
    return SimpleNamespace(result=factory(target.kind), mapping=target)


def _emit_mapping(emitter, node, name, record, before, source, wanted):
    from .native_classes import Expression, shape
    mappings = emitter.model.mappings
    target = record.mapping
    owner = emitter.fresh()
    if name == 'copy' or target.category == 'dict':
        built = mappings.emit_builtin(emitter, node, target.category, [source], {}, target.kind)
        return Expression('{' + before + emitter.coerce(built, wanted, node) + '}', wanted)
    target.emitted = True
    loan, key, other = emitter.fresh(), emitter.fresh(), emitter.fresh()
    target_value = Expression(owner, target.kind)
    insert = mappings.cpython_sets.insert(emitter, node, target_value, Expression(key + '.clone()', shape(source.kind.record.key)))
    code = ('let ' + owner + '=' + mappings._new(emitter, target) + ';{let ' + other + '=(' + source.code + ').clone();let ' + loan + '='
            + other + '.borrow();for (' + key + ',_,_) in ' + loan + '.entries(){' + insert + '}}')
    return Expression('{' + before + code + emitter.coerce(target_value, wanted, node) + '}', wanted)


def _list_type(emitter, kind, node):
    from .native_classes import ClassUnsupported
    rust = emitter.rust_type(kind)
    if not rust.startswith('ClassList<'):
        raise ClassUnsupported(node, 'this list uses a specialized storage layout that the copy adapter does not rebuild', proof='copy module list storage')
    return rust


def _shallow(emitter, node, kind, code):
    from .native_unions import construct, project, union_kind
    if union_kind(kind) and any(_cursor_copy_kind(part) is not None for part in alternatives(kind)):
        return project(kind, code, lambda part, value: construct(kind, part, _shallow(emitter, node, part, value)))
    operation = _cursor_copy_kind(kind)
    if operation is not None:
        record = kind.record
        state = emitter.fresh()
        if operation == 'list':
            # listiter.__setstate__ clamps the saved position to the live length.
            fields = [f'source:{state}.source.clone()',
                      f'index:{state}.source.as_ref().map_or(0,|list|{state}.index.min(list.borrow().len()))']
        else:
            fields = [f'source_{index}:{state}.source_{index}.clone()' for index in range(len(record.input_types))]
            fields.append(f'strict:{state}.strict')
        return f'{{let {state}=({code}).borrow();Rc::new(RefCell::new(ClassIteratorState_{record.index}{{' + ','.join(fields) + '}))}'
    if isinstance(kind, ListType):
        _list_type(emitter, kind, node)
        values = emitter.fresh()
        return '{let ' + values + '=(' + code + ').borrow().clone();class_list(' + values + ')}'
    return '(' + code + ').clone()'


def _deep(emitter, node, kind, code, memo):
    from .native_types import tuple_field
    if not isinstance(kind, (ListType, TupleType, TupleSequenceType)):
        return '(' + code + ').clone()'
    if isinstance(kind, TupleType):
        holder = emitter.fresh()
        fields = [_deep(emitter, node, field, tuple_field(holder, index) + '.clone()', memo) for index, field in enumerate(kind.fields)]
        return '{let ' + holder + '=(' + code + ').clone();(' + ''.join(field + ',' for field in fields) + ')}'
    if isinstance(kind, TupleSequenceType):
        from .native_types import immutable
        holder, item, key, result = emitter.fresh(), emitter.fresh(), emitter.fresh(), emitter.fresh()
        emitter.model.materialized_tuple = True
        if immutable(kind.element):
            # Every item copies to itself, so deepcopy returns the tuple itself.
            return '(' + code + ').clone()'
        rust = emitter.rust_type(kind)
        # A tuple holding copied containers is a new tuple, memoized by identity.
        return ('{let ' + holder + '=(' + code + ').clone();let ' + key + '=' + holder + '.0.as_ref().map(|shared|std::rc::Rc::as_ptr(shared) as *const () as usize);'
                + 'match ' + key + '.and_then(|key|' + memo + '.get(&key).map(|found|found.downcast_ref::<' + rust + '>().expect("deepcopy memo type").clone())){Some(found)=>found,None=>{'
                + 'let mut values=Vec::new();for ' + item + ' in ' + holder + '.iter().cloned(){values.push('
                + _deep(emitter, node, kind.element, item, memo) + ');}let ' + result + ':' + rust + '=NativeTuple::from_vec(values);'
                + 'if let Some(key)=' + key + '{' + memo + '.insert(key,Box::new(' + result + '.clone()));}' + result + '}}}')
    rust = _list_type(emitter, kind, node)
    source, key, target, items, item = (emitter.fresh() for _ in range(5))
    return ('{let ' + source + '=(' + code + ').clone();let ' + key + '=Rc::as_ptr(&' + source + ') as *const () as usize;'
            + 'if let Some(found)=' + memo + '.get(&' + key + '){found.downcast_ref::<' + rust + '>().expect("deepcopy memo type").clone()}'
            + 'else{let ' + target + ':' + rust + '=class_list(Vec::new());' + memo + '.insert(' + key + ',Box::new(' + target + '.clone()));'
            + 'let ' + items + '=' + source + '.borrow().clone();' + target + '.borrow_mut().reserve(' + items + '.len());'
            + 'for ' + item + ' in ' + items + '{let value=' + _deep(emitter, node, kind.element, item, memo) + ';' + target + '.borrow_mut().push(value);}'
            + target + '}}')
