"""C3 lookup over statically proved ordinary source class hierarchies."""
import ast
from dataclasses import dataclass


def _rebound(model, unit, key, definition):
    for node in ast.walk(unit.tree):
        if node is definition:continue
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load) or isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.alias, ast.arg)):
            if model.unit.resolved_names.get(id(node)) == key:return True
    return False


def static_base(model, unit, node, discover=None):
    """The ClassPlan named by a single statically known base, else None."""
    if len(node.bases) != 1:return None
    return _named_base(model, unit, node, node.bases[0], discover)


def _named_base(model, unit, node, expression, discover):
    from .native_classes import ClassUnsupported
    if not isinstance(expression, ast.Name):return None
    key = model.unit.resolved_names.get(id(expression))
    base = model.classes.get(key)
    if base is None and discover is not None:
        for statement in unit.tree.body:
            if statement is node:
                break
            if isinstance(statement, ast.ClassDef) and model.definition_name(statement) == key:
                base = discover(unit, statement)
                break
    if base is None or not isinstance(base.node, ast.ClassDef) or base.node not in unit.tree.body:return None
    if node.keywords and not base.typed_dict:return None
    if base.node.bases and base.base is None and not(base.abc_root or base.typed_dict):return None
    if _rebound(model, unit, key, base.node):
        raise ClassUnsupported(expression, 'this base class name is rebound, so the class object it names at definition time is not statically known; dynamic base resolution is not implemented',
                               proof='statically known base class')
    return base


def static_bases(model, unit, node, discover):
    """Prove a same-module, ordinary multiple-base layout and its C3 order."""
    from .native_classes import ClassUnsupported

    bases = tuple(_named_base(model, unit, node, expression, discover) for expression in node.bases)
    if node.keywords or node.decorator_list or any(base is None for base in bases):
        raise ClassUnsupported(node, 'multiple bases require statically known ordinary source classes in the same module',
                               proof='stable ordinary multiple-base layout')
    if len(set(bases)) != len(bases):
        raise ClassUnsupported(node, 'duplicate source base class; CPython rejects this class definition',
                               proof='distinct source bases')
    order = _c3(node, bases)
    definitions = (node, *(base.node for base in order))
    for base in order:
        if (base.module_name != unit.name or base.abc_hierarchy or base.typed_dict
                or base.node.decorator_list or base.node.keywords or base.base is None and base.node.bases):
            raise ClassUnsupported(node, 'multiple inheritance across special, decorated or imported ancestor layouts is not implemented',
                                   proof='same-module ordinary C3 hierarchy')
    for definition in definitions:
        _check_multiple_namespace(model, definition)
    return bases, order


def _check_multiple_namespace(model, definition):
    from .native_classes import ClassUnsupported

    scope = model.unit.scope_for(definition).ordinal
    if any(row.owner == scope and row.name == '__slots__' and row.role != 'load' for row in model.unit.bindings):
        raise ClassUnsupported(definition, 'multiple inheritance with __slots__ needs Python instance layout conflict and descriptor handling',
                               proof='ordinary dictionary-backed multiple inheritance')
    for statement in definition.body:
        fixed = (isinstance(statement, (ast.Pass, ast.FunctionDef))
                 or isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)
                 or isinstance(statement, ast.Assign) and all(isinstance(target, ast.Name) for target in statement.targets)
                 or isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name))
        if not fixed:
            raise ClassUnsupported(statement, 'multiple inheritance needs a fixed class namespace; this class-body statement can change which C3 member is found',
                                   proof='stable C3 class member publication')


def _c3(node, bases):
    """Merge the parent linearizations with their declared precedence."""
    from .native_classes import ClassUnsupported

    lists = [[base, *_ancestors(base)] for base in bases] + [list(bases)]
    order = []
    while lists:
        head = next((row[0] for row in lists if not any(row[0] in other[1:] for other in lists)), None)
        if head is None:
            raise ClassUnsupported(node, 'the source base classes have no consistent Python C3 method resolution order',
                                   proof='consistent C3 method resolution order')
        order.append(head)
        for row in lists:
            if row[0] is head:row.pop(0)
        lists = [row for row in lists if row]
    return tuple(order)


def inherit_multiple(model, node, base):
    if base is None or not base.source_mro:return ()
    _check_multiple_namespace(model, node)
    return (base, *base.source_mro)


def guard_namespace_mutation(owner, node):
    if not(owner.source_mro or owner.multiple_subclass):return
    from .native_classes import ClassUnsupported

    raise ClassUnsupported(node, 'mutating a class in a multiple-inheritance hierarchy needs live C3 member lookup',
                           proof='stable multiple-inheritance namespace')

def imported_base(model, unit, node):
    """Resolve an earlier explicit source import to its original class declaration."""
    from .native_classes import ClassUnsupported

    if len(node.bases) != 1 or node.keywords:
        return None
    expression = node.bases[0]
    qualifier = expression.value if isinstance(expression, ast.Attribute) else expression
    if not isinstance(qualifier, ast.Name):
        return None
    key = model.unit.resolved_names.get(id(qualifier))
    for statement in unit.tree.body:
        if statement is node:
            break
        if not isinstance(statement, (ast.ImportFrom, ast.Import)) or any(alias.name == '*' for alias in statement.names):
            continue
        for binding in model.unit.import_bindings(statement):
            if binding.name != key:
                continue
            if isinstance(expression, ast.Attribute):
                if binding.exported_name is not None or binding.bound_module != binding.module:
                    return None
                name = expression.attr
            else:
                if binding.exported_name is None:
                    return None
                name = binding.exported_name
            module = model.module_linker.modules.get(binding.module)
            if module is None or module.native_adapter or module.source_unit is None:
                return None
            source = module.source_unit
            exported = model.unit.global_name(source.name, name)
            declarations = [item for item in source.tree.body
                            if isinstance(item, ast.ClassDef) and item.name == name]
            if (_rebound(model, unit, key, binding.node) or len(declarations) != 1
                    or _rebound(model, source, exported, declarations[0])):
                raise ClassUnsupported(expression, 'this imported base needs a stable local import binding and one directly published source class; replaced, conditional and re-exported bases need dynamic class resolution',
                                       proof='statically known imported base class')
            return source, declarations[0]
    return None


def class_module(owner, declaring, reference):
    """Select the module captured by an original class in this instance's MRO."""
    while owner is not declaring and owner.module_name != declaring.module_name:
        reference = '(' + reference + ').base.as_ref().expect("validated source base")'
        owner = owner.base
    return '(' + reference + ').module'


def method_module(owner, method, reference):
    from .native_call_context_effects import source_plan

    original = source_plan(method)
    declaring = original.owner if original is not None and original.owner is not None else owner
    return class_module(owner, declaring, reference)


def mro_indices(owner):
    """Class indices of the source class and its C3 ancestors."""
    return {owner.index, *(ancestor.index for ancestor in _ancestors(owner))}


def _ancestors(owner):
    if owner.source_mro:
        yield from owner.source_mro
        return
    owner = owner.base
    while owner is not None:
        yield owner
        owner = owner.base


def direct_bases(owner):
    if owner.base is None:return ()
    return owner.base, *owner.secondary_bases


def source_reference(owner, target, reference):
    """Select the actual class reference along a statically proved base path."""
    if owner is target:return reference
    for index, base in enumerate(direct_bases(owner)):
        if target is not base and target not in _ancestors(base):continue
        value = ('(' + reference + ').base.as_ref().expect("validated source base")' if index == 0
                 else '&(' + reference + ').other_bases[' + str(index - 1) + ']')
        return source_reference(base, target, value)
    raise ValueError('target is not a proved source ancestor')


def publication_fields(model, owner):
    if not getattr(model, 'class_ancestry_required', False):return ''
    fields=',base:None' if owner.base is None else f',base:Some(class_publication_base_{owner.index})'
    if getattr(model, 'multiple_class_bases', False):
        refs = ','.join(f'class_publication_base_{owner.index}_{index}'
                        for index in range(1, len(owner.secondary_bases) + 1))
        fields+=',other_bases:Box::new(['+refs+'])'
    return fields


def inherited_member(namespaces, owner, name):
    """The base member a subclass lookup of ``name`` resolves to, or None for an own member.

    Class declarations and prepared subclass writes own their own slots.
    Other names refer to the base slot. Special data names belong to each
    class; special methods are inherited.
    """
    base = getattr(owner, 'base', None)
    if base is None or name in getattr(namespaces, 'own_names', {}).get(owner.index, ()):return None
    if owner.source_mro:
        member = next((candidate for ancestor in owner.source_mro
                       if (candidate := namespaces.members.get((ancestor.index, name))) is not None
                       and candidate.owner is ancestor), None)
    else:
        member = namespaces.member(base, name)
    if member is not None and namespaces.special_name(name) and member.plan is None:return None
    return member


def defined_in_chain(namespaces, owner, name):
    return any((ancestor.index, name) in namespaces.members or name in namespaces.own_names.get(ancestor.index, ())
               for ancestor in _ancestors(owner))


def prepare_base(model, plan, node, environment):
    """Evaluate the base expression of an inheriting class definition; False when not inheriting."""
    from .native_classes import ClassUnsupported, shape
    from .native_module_linking import ClassReferenceType
    owner = model.classes[model.definition_name(node)]
    if owner.typed_dict:
        from .native_typed_dict import prepare
        prepare(model, plan, owner, environment)
        return True
    if owner.abc_root:
        from .native_abc import verify
        verify(model, plan, node.bases[0], environment, 'ABC')
        return True
    if owner.base is None:return False
    for expression, base in zip(node.bases, direct_bases(owner)):
        kind = shape(model.expression(plan, expression, environment))
        if kind is None and not model.final:
            from .native_guard_flow import AnalysisPending
            raise AnalysisPending()
        if kind != ClassReferenceType(base.index):
            raise ClassUnsupported(expression, 'the base expression does not evaluate to the statically proved base class', types=(('base', kind),),
                                   proof='statically known base class')
    from .native_class_slots import check_inherited_namespace
    check_inherited_namespace(model, owner)
    return True


def emit_base(emitter, node):
    owner = emitter.model.classes[emitter.model.definition_name(node)]
    if owner.abc_root:return 'let _=' + emitter.expression(node.bases[0]).code + ';'
    if owner.typed_dict and owner.base is None:return 'let _=' + emitter.expression(node.bases[0]).code + ';'
    if owner.base is None:return ''
    stem = 'class_publication_base_' + str(owner.index)
    retain = getattr(emitter.model, 'class_ancestry_required', False)
    return ''.join('let ' + (stem + ('_' + str(index) if index else '') if retain else '_')
                   + '=' + emitter.expression(expression).code + ';' for index, expression in enumerate(node.bases))


def analyze_union_instance_attribute(namespaces, plan, node, receiver_kind, environment):
    """A class data attribute read through a union of source instances (``o.kind`` for ``A | B``).

    Each alternative reads its own instance dictionary first and then its class
    namespace (an inherited slot is the base's). Methods and descriptors keep
    their existing paths.
    """
    from .native_classes import Cell, Environment, InstanceType
    from .native_source_descriptors import analyze as analyze_descriptor
    from .native_types import alternatives
    kinds = alternatives(receiver_kind)
    if len(kinds) < 2 or not all(isinstance(kind, InstanceType) for kind in kinds):return None
    name = namespaces.model.resolved_name(plan, node)
    members, written, owners = [], [], []
    result = Cell()
    merged = None
    for kind in kinds:
        owner = namespaces.model.classes[kind.name]
        member = namespaces.lookup(owner, name)
        if member is None or member.plan is not None:return None
        namespaces.check_metadata(member, node)
        branch = Environment(environment)
        value = namespaces.chain_value(member, node) if member.data_slot_optional else namespaces.field(member, node)
        descriptor = analyze_descriptor(namespaces, plan, node, value, namespaces.model.cell_for_kind(kind), owner, branch)
        namespaces.model.namespace.contribute(result, value if descriptor is None else descriptor, node, force=True)
        merged = branch if merged is None else namespaces.model.join(merged,branch,node,'source_descriptor_alternatives')
        field = owner.fields.get(name)
        written.append(field is not None and field.written)
        if written[-1]:namespaces.model.namespace.contribute(result, field.cell, node, force=True)
        members.append(member)
        owners.append(owner.index)
    namespaces.model.replace_environment(environment,merged)
    site = (plan.index, id(node))
    namespaces.attribute_reads[site] = tuple(members)
    namespaces.instance_reads[site] = tuple(written)
    namespaces.read_owners[site] = tuple(owners)
    return namespaces.model.remember(plan, node, result)


def _super_site(model, plan, function, *, property_frame=False):
    """Find the defining class and first parameter of a super attribute lookup."""
    from .native_classes import ClassUnsupported
    if not (isinstance(function, ast.Attribute) and isinstance(function.value, ast.Call)
            and isinstance(function.value.func, ast.Name) and function.value.func.id == 'super'):return None
    if model.resolved_name(plan, function.value.func) != 'super':return None
    # A local, enclosing or rebound global ``super`` shadows the builtin.
    lexical = getattr(model, 'lexical', None)
    if ('super' in plan.declared or 'super' in getattr(model, 'global_written_names', ())
            or lexical is not None and (lexical.field_for(function.value.func) is not None or lexical.function_for(function.value.func) is not None)):
        return None
    call = function.value
    owner = plan.owner
    registry = getattr(model, 'class_namespaces', None)
    if (call.args or call.keywords or owner is None or registry is None or plan.class_body is not None
            or not isinstance(plan.node, ast.FunctionDef) or plan.node not in owner.node.body or not plan.parameters
            or plan.node.args.posonlyargs + plan.node.args.args == []):
        raise ClassUnsupported(call, 'super() outside a plain method body needs the __class__ cell and first-argument lookup of its frame; zero-argument super() is implemented in methods of single-inheritance source classes',
                               proof='zero-argument super() frame lookup')
    if owner.source_mro or owner.multiple_subclass:
        raise ClassUnsupported(call, 'super() in a multiple-inheritance hierarchy needs lookup after the defining class in the actual receiver C3 order',
                               proof='cooperative multiple-inheritance super')
    descriptor = registry.member(owner, model.unit.name_for(plan.node)).descriptor
    if descriptor not in {'function', 'classmethod'} and not (property_frame and descriptor == 'property'):
        raise ClassUnsupported(call, 'zero-argument super() needs a receiver in its method frame; plain methods and canonical classmethods are supported',
                               proof='zero-argument super() frame lookup')
    receiver = (plan.node.args.posonlyargs + plan.node.args.args)[0]
    name = model.resolved_name(plan, receiver)
    scope = model.unit.scope_for(plan.node).ordinal
    if any(binding.owner == scope and binding.name == receiver.arg and binding.role not in {'load', 'parameter'} for binding in model.unit.bindings):
        raise ClassUnsupported(call, 'super() reads the current value of the first argument; rebinding that argument is not implemented', proof='zero-argument super() frame lookup')
    if any(binding.owner == scope and binding.name == receiver.arg and binding.scope != scope for binding in model.unit.bindings):
        raise ClassUnsupported(call, 'super() with a first argument that nested scopes capture needs reading it through its cell; that receiver capture is not implemented', proof='zero-argument super() frame lookup')
    return owner, receiver, name, descriptor


@dataclass(frozen=True)
class SuperRead:
    receiver: ast.arg
    value: object
    target: object = None


def analyze_super_read(model, plan, node, environment):
    """Bind a base method or property when it is read through super()."""
    from .native_bound_methods import SuperMethodTarget
    from .native_classes import ClassUnsupported, InstanceType, shape
    from .native_guard_flow import AnalysisPending

    site = _super_site(model, plan, node, property_frame=True)
    if site is None:
        return None
    owner, receiver, name, descriptor = site
    member = model.class_namespaces.lookup(owner.base, model.resolved_name(plan, node)) if owner.base else None
    value = environment.get(name)
    kind = shape(value) if value is not None else None
    if kind is None and not model.final:
        raise AnalysisPending()
    if (descriptor == 'classmethod' or not isinstance(kind, InstanceType) or member is None
            or member.dynamic_slot or member.optional_slot or member.plan is None
            or getattr(member, 'function_slot_writes', False)):
        raise ClassUnsupported(node, 'a retained super attribute requires a sealed source method or property and a typed instance receiver',
                               types=(('receiver', kind),), proof='super attribute descriptor and receiver')
    records = model.__dict__.setdefault('super_reads', {})
    if member.descriptor == 'property':
        result = model.properties.access(plan, node, value, environment, base_member=member)
        records[plan.index, id(node)] = SuperRead(receiver, model.flow_copy(value))
        return result
    if member.descriptor != 'function':
        raise ClassUnsupported(node, 'this super attribute uses a descriptor other than a source method or property',
                               proof='super attribute descriptor protocol')
    definition = model.callable_cells.definition(member.plan)
    target = SuperMethodTarget(definition, kind.name, model.classes[kind.name].index)
    model.callable_cells.bound_methods.used.add(target)
    records[plan.index, id(node)] = SuperRead(receiver, model.flow_copy(value), target)
    return model.cell(plan, node, 'function', (target,))


def emit_super_read(emitter, node):
    from .native_classes import Expression, shape
    from .native_class_globals import narrow_binding

    record = getattr(emitter.model, 'super_reads', {}).get((emitter.plan.index, id(node)))
    if record is None:
        return None
    receiver = _receiver(emitter, node, record.receiver)
    receiver = narrow_binding(emitter, node, receiver.kind, shape(record.value), receiver.code)
    before, receiver = emitter.capture(receiver)
    if record.target is not None:
        return emitter.model.callable_cells.bound_methods.expression(emitter, record.target, receiver, setup=before)
    value = emitter.model.properties.emit_access(emitter, node, receiver)
    return Expression('{' + before + value.code + '}', value.kind)


@dataclass(frozen=True)
class SuperCall:
    method: object
    receiver: ast.arg
    receiver_value: object
    fixed_arguments: tuple | None = None
    expanded_targets: dict | None = None
    class_member: object = None


def analyze_super_call(model, plan, node, environment):
    """``super().name(args)`` binds ``name`` from the next class in the MRO to the receiver."""
    from .native_classes import Cell, ClassUnsupported, shape
    from .native_module_linking import ClassReferenceType
    from .native_types import alternatives
    if not isinstance(node, ast.Call):return None
    site = _super_site(model, plan, node.func)
    if site is None:return None
    owner, receiver, name, descriptor = site
    attribute = model.resolved_name(plan, node.func)
    records = model.__dict__.setdefault('super_calls', {})
    if owner.base is None:
        # object is the only remaining class; object.__init__() takes no arguments.
        if descriptor != 'function' or attribute != '__init__' or node.args or node.keywords:
            raise ClassUnsupported(node, 'this object method through super() is not implemented; super().__init__() with no arguments is', proof='object methods through super()')
        records[(plan.index, id(node))] = None
        return model.cell(plan, node, 'none')
    member = model.class_namespaces.lookup(owner.base, attribute)
    if member is None or member.plan is None or member.descriptor != descriptor or getattr(member, 'function_slot_writes', False):
        raise ClassUnsupported(node, 'super() attribute lookup needs a stable base method with the same binding protocol as the enclosing method',
                               proof='super() method binding')
    class_member = member if descriptor == 'classmethod' else None
    value = environment.get(name)
    if value is None:
        if not model.final:
            from .native_guard_flow import AnalysisPending
            raise AnalysisPending()
        raise ClassUnsupported(node, 'the super() receiver is not bound here', proof='zero-argument super() frame lookup')
    if class_member is not None:
        kind = shape(value)
        if kind is None and not model.final:
            from .native_guard_flow import AnalysisPending
            raise AnalysisPending()
        owners = model.class_namespaces.owners
        if not all(isinstance(part, ClassReferenceType) and owner.index in mro_indices(owners[part.definition])
                   for part in alternatives(kind)):
            raise ClassUnsupported(node.func, 'this classmethod super() needs class receivers derived from the defining class',
                                   types=(('receiver', kind),), proof='actual classmethod receiver ancestry')
    from .native_literal_keyword_calls import applies as has_literal_keywords, analyze as analyze_literal_keywords
    spreads = [item.value for item in node.args if isinstance(item, ast.Starred)]
    literal_keywords = has_literal_keywords(node)
    fixed = spreads and not literal_keywords and all(isinstance(source, ast.Tuple)
                and not any(isinstance(item, ast.Starred) for item in source.elts) for source in spreads)
    if fixed:
        from .call_semantics import Argument, CallArguments, CallBindingError, normalize_call
        from .native_classes import tuple_cell

        arguments = []
        positional = []
        call = normalize_call(node, allow_starred=True)
        for argument in call.positional:
            current = model.expression(plan, argument.expression, environment)
            if argument.spread:
                if not tuple_cell(current):
                    from .native_abrupt_values import empty
                    if empty(current):
                        raise ClassUnsupported(argument.expression, 'this starred operand raises before producing its fixed tuple',
                                               proof='fixed super() tuple capture')
                    if not model.final:
                        from .native_guard_flow import AnalysisPending
                        raise AnalysisPending()
                    raise ClassUnsupported(argument.expression, 'expanded super() tuple fields remain unresolved',
                                           proof='fixed super() tuple capture')
                positional.extend(current.root().args)
                arguments.extend(Argument(argument.expression) for _ in current.root().args)
            else:
                positional.append(current)
                arguments.append(argument)
        keywords = [(argument.name, model.expression(plan, argument.expression, environment))
                    for argument in call.keywords]
        flattened = CallArguments(tuple(arguments), call.keywords)
        try:
            member.plan.signature.plan(flattened, implicit_count=1, allow_variadic=True)
        except CallBindingError as error:
            raise ClassUnsupported(node, str(error), proof='fixed super() argument binding') from None
        records[(plan.index, id(node))] = SuperCall(member.plan, receiver, value, fixed_arguments=(flattened, call),
                                                    class_member=class_member)
        result = model.bind_captured(plan, node, member.plan, [value, *positional], keywords, environment)
        return model.remember(plan, node, result)
    if spreads or literal_keywords:
        from .native_classes import InstanceType
        from .native_bound_methods import SuperMethodTarget
        from .native_class_descriptors import ClassMethodTarget

        kind = shape(value)
        if kind is None and not model.final:
            from .native_guard_flow import AnalysisPending
            raise AnalysisPending()
        receiver_type = ClassReferenceType if class_member is not None else InstanceType
        if not all(isinstance(part, receiver_type) for part in alternatives(kind)):
            raise ClassUnsupported(node.func, 'expanded super() method arguments require proved source receiver types',
                                   types=(('receiver', kind),), proof='typed expanded super() receiver')
        definition = model.callable_cells.definition(member.plan)
        if class_member is None:
            targets = {part: SuperMethodTarget(definition, part.name, model.classes[part.name].index)
                       for part in alternatives(kind)}
        else:
            owners = model.class_namespaces.owners
            targets = {part: ClassMethodTarget(definition, model.class_key(owners[part.definition]), part.definition)
                       for part in alternatives(kind)}
            model.class_namespaces.observe_method(class_member, node.func)
        model.callable_cells.bound_methods.used.update(targets.values())
        records[(plan.index, id(node))] = SuperCall(member.plan, receiver, value, expanded_targets=targets,
                                                    class_member=class_member)
        callee = Cell('function', tuple(targets.values()))
        if literal_keywords:
            return analyze_literal_keywords(model, plan, node, environment, callee=callee)
        return model.expanded_calls.analyze(plan, node, environment, callee=callee, fixed_target=True)

    arguments = [model.expression(plan, item, environment) for item in node.args]
    keywords = [(item.arg, model.expression(plan, item.value, environment)) for item in node.keywords]
    records[(plan.index, id(node))] = SuperCall(member.plan, receiver, value, class_member=class_member)
    return model.bind_call(plan, node, member.plan, [value] + arguments, keywords, environment)


def _receiver(emitter, node, receiver):
    """The current value of the receiver parameter, wherever this frame keeps it."""
    from .native_classes import Expression
    from .native import _string
    model, plan = emitter.model, emitter.plan
    name = model.resolved_name(plan, receiver)
    from .native_classes import shape
    kind = shape(plan.arguments[name])
    from .native_scalar_data_parameters import parameter
    entry = parameter(model, plan, name)
    if entry is not None:return Expression('class_argument_' + str(entry[0]) + '.as_ref()', kind)
    from .native_primitive_parameter_places import lookup
    direct = lookup(emitter, name)
    if direct is not None:return Expression('(' + direct.code + ').clone()', direct.kind)
    message = "UnboundLocalError: cannot access local variable '" + receiver.arg + "' where it is not associated with a value"
    return Expression(emitter.at(emitter.slot(name, kind) + '.clone().ok_or_else(||' + _string(message) + '.to_owned())', node), kind)


def emit_super_call(emitter, node):
    from .native_classes import Expression, shape
    from .native_class_globals import narrow_binding
    records = getattr(emitter.model, 'super_calls', {})
    key = (emitter.plan.index, id(node))
    if key not in records:return None
    record = records[key]
    if record is None:return Expression('()', 'none')
    loaded = _receiver(emitter, node, record.receiver)
    loaded = narrow_binding(emitter, node, loaded.kind, shape(record.receiver_value), loaded.code)
    defining_module = None
    if record.class_member is not None and not emitter.own_module_method(record.method):
        from .native_unions import project

        def defining_module(reference):
            registry = emitter.model.class_namespaces
            return project(reference.kind, reference.code, lambda kind, code:
                           class_module(registry.owners[kind.definition], record.class_member.owner, code) + '.clone()')
    if record.fixed_arguments is not None:
        flattened, original = record.fixed_arguments
        return emitter.call_user(node, record.method, loaded, defining_module=defining_module,
                                 captured_arguments=lambda: _capture_super_tuple(emitter, flattened, original))
    if record.expanded_targets is not None:
        from .native_aot_callables import AotFunctionType
        from .native_statement_lifetimes import unbraced_expression
        from .native_unions import project

        setup, loaded = emitter.capture(loaded)
        targets = record.expanded_targets
        wanted = AotFunctionType.from_targets(tuple(targets.values()))
        def bind(kind, code):
            receiver = Expression(f'({code}).clone()', kind)
            if record.class_member is None:
                value = emitter.model.callable_cells.bound_methods.expression(emitter, targets[kind], receiver)
                return unbraced_expression(emitter.coerce(value, wanted, node))
            from .native_class_descriptors import emit_member
            registry = emitter.model.class_namespaces
            before, function = emitter.capture(registry.emit_get(emitter, node, receiver, record.class_member))
            value = emit_member(registry, emitter, node, record.class_member, receiver, function)
            return '{' + before + emitter.coerce(value, wanted, node) + '}'
        callee = Expression('{' + setup + project(loaded.kind, loaded.code, bind) + '}', wanted)
        from .native_literal_keyword_calls import applies, emit
        if applies(node):
            return emit(emitter, node, callee=callee)
        return emitter.model.expanded_calls.emit(emitter, node, callee=callee)
    return emitter.call_user(node, record.method, loaded, defining_module=defining_module)


def _capture_super_tuple(emitter, flattened, original):
    from .native_classes import Expression
    from .native_types import tuple_field

    setup = []
    values = []
    for argument in original.evaluation_order:
        before, value = emitter.capture(emitter.expression(argument.expression))
        setup.append(before)
        if argument.spread:
            values.extend(Expression(tuple_field(value.code, index), field)
                          for index, field in enumerate(value.kind.fields))
        else:
            values.append(value)
    return ''.join(setup), flattened, iter(values)
