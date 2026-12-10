"""Ordered extraction for typed mapping and source-class patterns."""
import ast


def _unsupported(pattern, detail):
    from .native_classes import ClassUnsupported
    return ClassUnsupported(pattern, detail, operation='match pattern', proof='native structural pattern matching')


def _dict_record(pattern, kind):
    from .native_class_mappings import mapping_kind
    from .native_mapping_proxy import proxy
    if proxy(kind):
        raise _unsupported(pattern, 'mappingproxy patterns need dispatch on the underlying mapping and its get method')
    if not mapping_kind(kind) or kind.record.category != 'dict':
        return None
    if kind.record.flavor != 'dict':
        raise _unsupported(pattern, 'mapping patterns require a typed get adapter for this mapping class')
    if pattern.rest is not None:
        raise _unsupported(pattern, 'mapping patterns with a double-star capture need an ordered mapping remainder')
    return kind.record


def _class_fields(model, pattern, kind, class_kind):
    from .native_class_inheritance import mro_indices
    from .native_classes import InstanceType
    from .native_module_linking import ClassReferenceType
    registry = getattr(model, 'class_namespaces', None)
    if class_kind is None and not model.final:
        return None
    if registry is None or not isinstance(class_kind, ClassReferenceType):
        raise _unsupported(pattern, 'class patterns need one retained source class; builtin and dynamic class patterns need a class extraction adapter')
    target = registry.owners[class_kind.definition]
    if target.typed_dict:
        raise _unsupported(pattern, 'TypedDict classes reject instance checks and need the class-pattern TypeError path')
    if not isinstance(kind, InstanceType):
        return None
    actual = model.classes[kind.name]
    if class_kind.definition not in mro_indices(actual):
        return None
    positions = ()
    if pattern.patterns:
        positions = _match_args(model, pattern, target)
        if len(pattern.patterns) > len(positions):
            raise _unsupported(pattern, 'this source-class pattern has more positional subpatterns than its __match_args__ tuple')
    names = [*positions[:len(pattern.patterns)], *pattern.kwd_attrs]
    if len(set(names)) != len(names):
        raise _unsupported(pattern, 'repeated class-pattern attributes need ordered duplicate-attribute checks')
    fields = []
    for name in names:
        field = actual.fields.get(name)
        if registry.lookup(actual, name) is not None or name in actual.methods:
            raise _unsupported(pattern, f'class pattern attribute {name!r} needs descriptor or class-attribute lookup')
        if field is None or not field.written:
            return None
        fields.append((list(actual.fields).index(name), field.cell))
    return actual, fields


def _match_args(model, pattern, owner):
    from .native_classes import ClassUnsupported
    registry = model.class_namespaces
    from .native_class_inheritance import _ancestors
    for owner in (owner,*_ancestors(owner)):
        if '__match_args__' in registry.own_names.get(owner.index, ()):break
        if owner.node.decorator_list:
            raise _unsupported(pattern, 'positional class patterns need a source __match_args__ tuple; decorator-generated positions are unsupported')
    else:
        return ()
    scope = model.unit.scope_for(owner.node).ordinal
    stores = [binding for binding in model.unit.bindings
              if binding.owner == scope and binding.name == '__match_args__' and binding.role != 'load']
    for statement in owner.node.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target = statement.targets[0]
            if isinstance(target, ast.Name) and target.id == '__match_args__' and len(stores) == 1:
                if isinstance(statement.value, ast.Tuple) and all(
                    isinstance(item, ast.Constant) and type(item.value) is str for item in statement.value.elts
                ):
                    if any(isinstance(node, ast.Attribute) and node.attr == '__match_args__'
                           and isinstance(node.ctx, (ast.Store, ast.Del)) for node in model.iter_nodes()):
                        break
                    return tuple(item.value for item in statement.value.elts)
    raise ClassUnsupported(pattern, 'positional class patterns need a fixed literal __match_args__ tuple with no later writes',
                           operation='match pattern', proof='class pattern positional attribute layout')


def analyze(model, plan, pattern, kind, environment):
    from .native_classes import shape
    from .native_types import alternatives
    if kind is None:
        return ()
    if len(alternatives(kind)) != 1:
        raise _unsupported(pattern, 'structural extraction for mapping or class patterns on a union subject needs typed alternative projection')
    if isinstance(pattern, ast.MatchMapping):
        from .native_class_mappings import key_supported
        record = _dict_record(pattern, kind)
        if record is None:
            return ()
        for key in pattern.keys:
            if isinstance(key, ast.Attribute):
                raise _unsupported(key, 'dynamic mapping keys need an ordered duplicate-key check and equality adapter')
            key_kind = shape(model.expression(plan, key, environment))
            if key_kind is not None and not key_supported(key_kind):
                raise _unsupported(key, 'this mapping pattern key has no typed equality and hash adapter')
        return zip(pattern.patterns, [record.value] * len(pattern.patterns))
    class_kind = shape(model.expression(plan, pattern.cls, environment))
    layout = _class_fields(model, pattern, kind, class_kind)
    if layout is None:
        return ()
    _, fields = layout
    return zip((*pattern.patterns, *pattern.kwd_patterns), (cell for _, cell in fields))


def _take_option(emitter, steps, lookup):
    option, value = emitter.fresh(), emitter.fresh()
    steps.append((True, f'let {option}={lookup};'))
    steps.append((False, option + '.is_some()'))
    steps.append((True, f'let {value}={option}.unwrap();'))
    return value


def emit(emitter, pattern, value, steps):
    from .native_classes import Expression, shape
    if isinstance(pattern, ast.MatchMapping):
        from .native_class_mappings import query_canonical
        record = _dict_record(pattern, value.kind)
        if record is None:
            steps.append((False, 'false'))
            return ()
        if pattern.keys:
            steps.append((False, f'({value.code}).borrow().len()>={len(pattern.keys)}'))
        keys = []
        for key in pattern.keys:
            before, captured = emitter.capture(emitter.expression(key))
            steps.append((True, before))
            keys.append(captured)
        extracted = []
        for key in keys:
            canonical = query_canonical(emitter, key, shape(record.key))
            name = emitter.fresh()
            lookup = f'({canonical}).and_then(|{name}|({value.code}).borrow().get(&{name}).cloned())'
            extracted.append(Expression(_take_option(emitter, steps, lookup), shape(record.value)))
        return zip(pattern.patterns, extracted)
    from .native_type_checks import emit as check_type
    before, target = emitter.capture(emitter.expression(pattern.cls))
    steps.append((True, before))
    layout = _class_fields(emitter.model, pattern, value.kind, target.kind)
    if layout is None:
        steps.append((False, 'false'))
        return ()
    steps.append((False, check_type(emitter, pattern, [value, target]).code))
    owner, fields = layout
    extracted = []
    for number, cell in fields:
        lookup = f'class_get_{owner.index}_{number}(&({value.code})).ok()'
        extracted.append(Expression(_take_option(emitter, steps, lookup), shape(cell)))
    return zip((*pattern.patterns, *pattern.kwd_patterns), extracted)
