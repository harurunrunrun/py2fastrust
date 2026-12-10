"""Typed shallow and deep copies for supported builtin values (Lib/copy.py, 3.14).

Immutable values (int, bool, float, None, str, bytes) are returned as they are.
copy.copy of a list builds a new list holding the same element objects.
copy.deepcopy keeps a memo keyed by object identity, as CPython does, so a list
reached twice inside the copied structure is copied once and stays shared in
the result, and a self-reference stays a self-reference. Tuples are copied
field by field. Packed arrays copy their buffer and use the same memo when
copied inside another container.
Shallow list iterator copies snapshot the position and keep the list handle.
Shallow zip copies keep the original input iterators and strict flag.
"""
from .native_arrays import ArrayType, array_kind, emit_copy as emit_array_copy
from .native_types import ListType, TupleType, TupleSequenceType, alternatives

NAMES = frozenset({'copy', 'deepcopy', 'replace'})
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


def _supported(kind, deep, *, arrays=True):
    from .native_unions import union_kind
    if kind in IMMUTABLE or arrays and isinstance(kind, ArrayType):
        return True
    if not deep and _cursor_copy_kind(kind) is not None:
        return True
    if union_kind(kind):
        return all(part in IMMUTABLE or arrays and isinstance(part, ArrayType)
                   or not deep and _cursor_copy_kind(part) is not None for part in alternatives(kind))
    if isinstance(kind, TupleType):
        return all(_supported(field, deep, arrays=arrays) for field in kind.fields)
    if isinstance(kind, TupleSequenceType):
        return _supported(kind.element, deep, arrays=arrays)
    if isinstance(kind, ListType):
        return not deep or _supported(kind.element, deep, arrays=arrays)
    return False


class CopyAdapter:
    NAMES = NAMES

    @staticmethod
    def analyze(model, plan, node, identity, call_arguments, arguments, keywords, environment, *, factory):
        from .native_classes import ClassUnsupported, shape
        if identity.name == 'replace':
            from .native_copy_replace import analyze
            return analyze(model,plan,node,arguments,keywords,factory)
        if identity.name == 'deepcopy':
            from .native_deepcopy_memo import bind, remember, supported_source
            from types import SimpleNamespace
            bound = bind(node,arguments,keywords)
            arguments = [bound['x']]
            value = bound['memo']
            if value is not None and shape(value) != 'none':
                result = factory()
                model.contribute(result,arguments[0],node)
                if not remember(model,plan,node,call_arguments,value,identity):
                    return SimpleNamespace(result=result)
                kind = shape(arguments[0])
                if not (kind is None and not model.final or supported_source(kind)):
                    raise ClassUnsupported(node,'copy.deepcopy() with a shared memo needs a supported typed copy graph with stable object identities; custom, recursive or unboxed tuple layouts are unsupported',
                                           types=(('source',kind),),proof='typed shared deepcopy copy graph')
                return SimpleNamespace(result=result,shared_memo=True)
        elif keywords or len(arguments) != 1:
            raise ClassUnsupported(node, 'copy.copy() requires one positional argument',
                                   proof='copy module argument binding')
        result = factory()
        kind = shape(arguments[0])
        if identity.name == 'copy':
            copied = _analyze_copy_slot(model, plan, node, arguments[0], environment, result)
            if copied is not None:return copied
        instance = _analyze_instance(model, node, kind, identity.name == 'deepcopy', result)
        if instance is not None:
            model.contribute(result, arguments[0], node)
            return instance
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
        if identity.name == 'replace':
            from .native_copy_replace import emit
            return emit(emitter,node,record,arguments,keywords)
        if identity.name == 'deepcopy':
            from .native_deepcopy_memo import bind
            bound = bind(node,arguments,keywords)
            value = bound['x']
        else:
            value = arguments[0]
        wanted = emitter.kind(node)
        before, source = emitter.capture(value)
        if getattr(record,'shared_memo',False):
            from .native_deepcopy_memo import emit
            copied = emit(emitter,node,source,bound['memo'])
            return Expression('{' + before + copied.code + '}',copied.kind)
        slots = getattr(record, 'slots', None)
        if slots:return _emit_copy_slot(emitter, node, record, before, source, wanted)
        if getattr(record, 'mapping', None) is not None:return _emit_mapping(emitter, node, identity.name, record, before, source, wanted)
        if getattr(record, 'instance', None) is not None:
            return _emit_instance(emitter, node, record, before, source, wanted, identity.name == 'deepcopy')
        if array_kind(source.kind):
            code = emit_array_copy(emitter, node, source).code
        elif identity.name == 'copy':
            code = _shallow(emitter, node, source.kind, source.code)
        else:
            memo = emitter.fresh()
            code = ('{let mut ' + memo + ':std::collections::HashMap<usize,Box<dyn std::any::Any>>=std::collections::HashMap::new();'
                    + _deep(emitter, node, source.kind, source.code, memo) + '}')
        if code is None:
            raise ClassUnsupported(node, 'this copied value has no builtin list/tuple storage representation', proof='copy module storage')
        return Expression(emitter.coerce(Expression('{' + before + code + '}', source.kind), wanted, node), wanted)


def _analyze_instance(model, node, kind, deep, result):
    from types import SimpleNamespace
    from .native_class_inheritance import _ancestors
    from .native_classes import ClassUnsupported, InstanceType, shape

    if not isinstance(kind, InstanceType):
        return None
    owner = model.classes[kind.name]
    registry = model.class_namespaces
    hooks = ('__new__', '__reduce__', '__reduce_ex__', '__getnewargs__', '__getnewargs_ex__',
             '__getstate__', '__setstate__', '__getattribute__', '__getattr__', '__setattr__', '__del__')
    if deep:
        hooks += ('__deepcopy__',)
    for hook in hooks:
        if registry.lookup(owner, hook) is not None or any(
                hook in base.methods for base in (owner, *_ancestors(owner))):
            raise ClassUnsupported(node, f'copy of this source instance needs its {hook} reconstruction protocol',
                                   types=(('value', kind),), proof='default instance reconstruction')
    if deep and model.final:
        for field in owner.fields.values():
            field_kind = shape(field.cell)
            if field_kind is not None and not _supported(field_kind, True):
                raise ClassUnsupported(node, f'copy.deepcopy of field {field.name!r} needs a memoized adapter for its retained value',
                                       types=(('field', field_kind),), proof='typed instance deepcopy field')
    return SimpleNamespace(result=result, instance=owner)


def _emit_instance(emitter, node, record, before, source, wanted, deep):
    from .native_class_identity_demand import token as identity_token
    from .native_classes import ClassUnsupported, Expression, shape
    from .native_constant_field_projection import selected as constant_field
    from .native_copy_scalar_fields import selected as copied_layout
    from .native_initialized_owned_fields import selected as initialized
    from .native_owned_class_lists import selected as owned_field
    from .native_owned_object_places import selected as owned_layout
    from .native_value_classes import selected as value_layout

    model, owner = emitter.model, record.instance
    if (owned_layout(model, owner) or value_layout(model, owner) or identity_token(model, owner)
            or model.class_key(owner) in model.gc_reaching_classes
            or any(owned_field(model, owner, index) for index in range(len(owner.fields)))):
        raise ClassUnsupported(node, 'this instance copy needs its specialized physical storage or collected ownership adapter',
                               types=(('value', source.kind),), proof='ordinary shared instance reconstruction')
    copied = copied_layout(model, owner)
    held = emitter.fresh()
    members = []
    if owner.index in getattr(model, 'published_metadata', ()):
        members.append(f'class_definition:ClassValueMetadata_{owner.index}')
    else:
        members.append(f'class_definition:{held}.class_definition.clone()')
    memo = emitter.fresh() if deep else None
    for index, field in enumerate(owner.fields.values()):
        if constant_field(model, owner, index):
            continue
        raw = f'{held}.field_{index}'
        if not deep or copied:
            value = raw + '.clone()'
        elif initialized(model, owner, index):
            value = _deep(emitter, node, shape(field.cell), raw + '.clone()', memo)
        else:
            item = emitter.fresh()
            nested = _deep(emitter, node, shape(field.cell), item + '.clone()', memo)
            value = f'match &{raw}{{Some({item})=>Some({nested}),None=>None}}'
        members.append(f'field_{index}:{value}')
    copied_value = f'ClassData_{owner.index}{{' + ','.join(members) + '}'
    if not copied:
        copied_value = 'RefCell::new(' + copied_value + ')'
    if deep:
        before += f'let mut {memo}:std::collections::HashMap<usize,Box<dyn std::any::Any>>=std::collections::HashMap::new();'
    before += f'let {held}={source.code}.borrow();'
    return emitter.encoded('{' + before + 'Rc::new(' + copied_value + ')}', source.kind, wanted, node)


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
        # Mapping reconstruction reuses entries. Packed arrays need the
        # recursive copy and memo used for lists and tuples.
        for part in (shape(record.key), shape(record.value) if record.category == 'dict' else 'none'):
            if part is not None and not _supported(part, True, arrays=False):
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



def _reserve(emitter, node, target, length):
    return emitter.at(f'{target}.try_reserve_exact({length}).map_err(|_|"MemoryError".to_owned())', node) + ';'


def _shallow(emitter, node, kind, code):
    from .native_classes import Expression
    from .native_unions import construct, project, union_kind
    if isinstance(kind, ArrayType):
        return emit_array_copy(emitter, node, Expression(code, kind)).code
    if union_kind(kind) and any(isinstance(part, ArrayType) or _cursor_copy_kind(part) is not None for part in alternatives(kind)):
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
        source, values = emitter.fresh(), emitter.fresh()
        return (f'{{let {source}=({code}).borrow();let mut {values}=Vec::new();'
                + _reserve(emitter, node, values, source+'.len()')
                + f'{values}.extend_from_slice(&{source});class_list({values})}}')
    return '(' + code + ').clone()'


def _deep(emitter, node, kind, code, memo, *, retain=False):
    from .native_classes import Expression
    from .native_types import tuple_field
    from .native_unions import construct, project, union_kind
    def insert(key, original, copy):
        if retain:
            return f'{memo}.remember({key},{original}.clone(),{copy}.clone());'
        return f'{memo}.insert({key},Box::new({copy}.clone()));'

    if isinstance(kind, ArrayType):
        source, key, result = (emitter.fresh() for _ in range(3))
        copied = emit_array_copy(emitter, node, Expression(source, kind, owned=False)).code
        return ('{let ' + source + '=&(' + code + ');let ' + key + '=Rc::as_ptr(&' + source + '.0) as *const () as usize;'
                + 'if let Some(found)=' + memo + '.get(&' + key + '){found.downcast_ref::<' + kind.rust + '>().expect("deepcopy memo type").clone()}'
                + 'else{let ' + result + '=' + copied + ';' + insert(key,'(*'+source+')',result) + result + '}}')
    if union_kind(kind) and (retain or any(isinstance(part, ArrayType) for part in alternatives(kind))):
        return project(kind, code, lambda part, value: construct(kind, part, _deep(emitter,node,part,value,memo,retain=retain)))
    if not isinstance(kind, (ListType, TupleType, TupleSequenceType)):
        return '(' + code + ').clone()'
    if isinstance(kind, TupleType):
        holder = emitter.fresh()
        fields = [_deep(emitter, node, field, tuple_field(holder, index) + '.clone()', memo, retain=retain) for index, field in enumerate(kind.fields)]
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
                + _deep(emitter,node,kind.element,item,memo,retain=retain) + ');}let ' + result + ':' + rust + '=NativeTuple::from_vec(values);'
                + 'if let Some(key)=' + key + '{' + insert('key',holder,result) + '}' + result + '}}}')
    rust = _list_type(emitter, kind, node)
    source, key, target, items, copied = (emitter.fresh() for _ in range(5))
    from .native_types import immutable
    if immutable(kind.element):
        fill = f'{copied}.extend_from_slice(&{items});'
    else:
        item = emitter.fresh()
        nested = _deep(emitter,node,kind.element,item,memo,retain=retain)
        fill = f'for {item} in {items}.iter().cloned(){{{copied}.push({nested});}}'
    reserve_memo = emitter.at(f'{memo}.try_reserve(1).map_err(|_|"MemoryError".to_owned())', node)
    return (f'{{let {source}=({code}).clone();let {key}=Rc::as_ptr(&{source}) as *const () as usize;'
            f'if let Some(found)={memo}.get(&{key}){{found.downcast_ref::<{rust}>().expect("deepcopy memo type").clone()}}'
            f'else{{{reserve_memo};let {target}:{rust}=class_list(Vec::new());' + insert(key,source,target) +
            f'{{let {items}={source}.borrow();let mut {copied}={target}.borrow_mut();'
            + _reserve(emitter, node, copied, items+'.len()') + fill + '}'
            + target + '}}')
