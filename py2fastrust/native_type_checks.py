"""Builtin primitive type predicates over captured values and finite tags."""
import ast
from .references import BuiltinIdentity


TYPE_NAMES = frozenset({'classmethod', 'int', 'bool', 'float', 'str', 'bytes', 'bytearray', 'list', 'range',
                        'slice', 'tuple', 'dict', 'set', 'map', 'zip', 'filter', 'enumerate', 'reversed'})


def requires_frames(analysis):
    return any(BuiltinIdentity('isinstance') in fact.identity.alternatives
               for scope in analysis.scopes.values() for fact in scope.calls.values())


def emit(emitter, node, arguments):
    from .native import _string
    from .native_classes import ClassUnsupported, Expression, domain
    from .native_aot_callables import function_kind, variant
    from .native_unions import project, union_kind
    value, classes = arguments

    def invalid():
        message = 'TypeError: isinstance() arg 2 must be a type, a tuple of types, or a union'
        return emitter.at(f'Err::<bool,String>({_string(message)}.to_owned())', node)

    def builtin_match(value, name):
        if name == 'dict':
            from .native_type_objects import BuiltinClass, isinstance_match
            return isinstance_match(emitter, value, BuiltinClass(name), node)
        if union_kind(value.kind):
            return project(value.kind, value.code, lambda kind, code:
                           builtin_match(Expression(code, kind), name))
        from .native_self_containers import SelfContainer
        if isinstance(value.kind,SelfContainer):return str(value.kind.category==name).lower()
        tag = domain(value.kind)
        if name == 'int':
            return str(tag in {'int', 'bool', 'int_bool'}).lower()
        if name == 'bool' and tag == 'int_bool':
            return f'matches!(&({value.code}),NativeScalar::Bool(_))'
        if name == 'tuple':return str(tag in {'tuple','tuple_sequence'}).lower()
        if name=='reversed':
            from .native_class_reverse_iterators import matches_builtin_reversed
            return matches_builtin_reversed(emitter,value)
        if name in {'map','zip','filter','enumerate'}:
            return str(tag == 'iterator' and value.kind.record.operation == name and not hasattr(value.kind.record, 'tool')).lower()
        return str(tag == name).lower()

    def check(classes):
        if getattr(classes.kind,'_native_runtime_generic_alias',False):
            return emitter.at('Err::<bool,String>("TypeError: isinstance() argument 2 cannot be a parameterized generic".to_owned())',node)
        from .native_context_exceptions import EXCEPTION_CLASS
        if classes.kind==EXCEPTION_CLASS:
            raise ClassUnsupported(node,'isinstance with a runtime __exit__ exception type requires dynamic exception class hierarchy dispatch',proof='native dynamic exception class info')
        from .native_type_objects import BuiltinClass,isinstance_match
        if isinstance(classes.kind,BuiltinClass):return isinstance_match(emitter,value,classes.kind,node)
        if getattr(classes.kind,'_native_runtime_type_union',False):
            return '('+'||'.join('('+isinstance_match(emitter,value,BuiltinClass(member),node)+')' for member in classes.kind.members)+')'
        if union_kind(classes.kind):
            return project(classes.kind, classes.code,
                           lambda kind, code: check(Expression(code, kind)))
        tag = domain(classes.kind)
        if tag == 'tuple':
            parts = [check(Expression(f'({classes.code}).{index}.clone()', kind))
                     for index, kind in enumerate(classes.kind.fields)]
            return '(' + '||'.join('(' + part + ')' for part in parts) + ')' if parts else 'false'
        if tag == 'tuple_sequence':
            owner, member = emitter.fresh(), emitter.fresh()
            branch = check(Expression(member, classes.kind.element))
            return ('{let ' + owner + '=' + classes.code + ';loop{let mut matched=false;'
                    'for ' + member + ' in ' + owner + '.as_slice().iter().cloned(){'
                    'if ' + branch + '{matched=true;break;}}break matched;}}')
        if getattr(classes.kind,'_native_exception_class',False):
            from .native_exception_values import exception_subclass
            def exception_match(candidate):
                if union_kind(candidate.kind):
                    return project(candidate.kind,candidate.code,lambda kind,code:exception_match(Expression(code,kind)))
                from .native_context_exceptions import ContextExceptionValue,matches_class
                if isinstance(candidate.kind,ContextExceptionValue):return matches_class(emitter,candidate.code,classes.kind)
                if not getattr(candidate.kind,'_native_exception_value',False):return 'false'
                from .native_special_exceptions import dynamic_os, possible_names
                record = candidate.kind.record
                if dynamic_os(record):
                    choices = possible_names(record)
                    matched = sorted(name for name in choices if exception_subclass(name, classes.kind))
                    if not matched or len(matched) == len(choices):return str(bool(matched)).lower()
                    variants = '|'.join(f'ClassExceptionKind::{name}' for name in matched)
                    return f'matches!(({candidate.code}).payload.class_kind(),{variants})'
                return str(exception_subclass(record.owner,classes.kind)).lower()
            return exception_match(value)
        from .native_module_linking import ClassReferenceType
        if isinstance(classes.kind,ClassReferenceType):
            from .native_typed_dict import class_owner
            if class_owner(emitter.model,classes.kind) is not None:
                return emitter.at('Err::<bool,String>("TypeError: TypedDict does not support instance and class checks".to_owned())',node)
            def source_match(candidate):
                if union_kind(candidate.kind):
                    return project(candidate.kind,candidate.code,lambda kind,code:source_match(Expression(code,kind)))
                if getattr(candidate.kind,'_native_named_tuple',False):
                    owner=getattr(candidate.kind.record,'owner',None)
                    return 'false' if owner is None else f'({classes.code}).definition=={owner.index}'
                if domain(candidate.kind)!='object':return 'false'
                owner=emitter.model.classes[candidate.kind.name]
                if getattr(owner,'base',None)is not None or getattr(owner,'subclassed',False):
                    # Hierarchy classes are module-level definitions executed
                    # once, so the class object for each index is unique.
                    from .native_class_inheritance import mro_indices
                    matched=str(classes.kind.definition in mro_indices(owner)).lower()
                    return '{let _=&('+classes.code+');'+matched+'}'
                if not isinstance(owner.node,ast.ClassDef)or owner.node.bases or owner.node.keywords:
                    from .native_classes import ClassUnsupported
                    raise ClassUnsupported(node,'source-class isinstance needs inheritance/metaclass instance-check dispatch for this class; that protocol is not implemented',types=(('instance',candidate.kind),),proof='source class inheritance and instance-check protocol')
                if not hasattr(emitter.model,'module_linker'):
                    from .native_classes import ClassUnsupported
                    raise ClassUnsupported(node,'source-class isinstance needs the retained class-definition reference in a linked native instance',proof='source class object identity')
                return 'Rc::ptr_eq(&('+candidate.code+').borrow().class_definition,&('+classes.code+'))'
            return source_match(value)
        if function_kind(classes.kind):
            from .native_callable_carriers import dispatch
            from .references import BuiltinIdentity
            from .native_module_calls import BuiltinRef
            def choose(identity,payload):
                if isinstance(identity,BuiltinIdentity)and identity.name in TYPE_NAMES:return builtin_match(value,identity.name)
                if isinstance(identity,BuiltinRef):
                    adapter=emitter.model.callable_cells.member_adapters.get(identity.module)
                    if adapter is not None and identity.name in getattr(adapter,'TYPES',()):return adapter.match_type(emitter,node,value,identity.name)
                return invalid()
            return dispatch(emitter,classes.kind,classes.code,choose)
        return invalid()

    return Expression(check(classes), 'bool')


BUILTIN_PARENTS = {'bool': 'int'}


def _class_identity(emitter, kind):
    """('builtin', name), ('source', owner) or ('exception', ExceptionClass) for a static class object, else None."""
    from .native_type_objects import BuiltinClass
    from .native_module_linking import ClassReferenceType
    from .native_aot_callables import function_kind
    if isinstance(kind, BuiltinClass):return 'builtin', kind.name
    if isinstance(kind, ClassReferenceType):
        owner = next((owner for owner in emitter.model.classes.values() if owner.index == kind.definition), None)
        return None if owner is None else ('source', owner)
    if getattr(kind, '_native_exception_class', False):return 'exception', kind
    if function_kind(kind) and not kind.definitions and not kind.members and not kind.methods and len(kind.builtins) == 1:
        name = kind.builtins[0].name
        if name in TYPE_NAMES or name == 'object':return 'builtin', name
    return None


def _subclass(emitter, node, derived, base):
    """recursive_issubclass over static class identities; None when this pair has no static answer."""
    from .native_exception_values import exception_subclass
    from .native_class_inheritance import mro_indices
    if base == ('builtin', 'object'):return True
    if derived[0] == 'source' and derived[1].typed_dict:
        return base == ('builtin','dict')
    if derived[0] == 'builtin' and base[0] == 'builtin':
        name = derived[1]
        while name is not None:
            if name == base[1]:return True
            name = BUILTIN_PARENTS.get(name)
        return False
    if derived[0] == 'exception' and base[0] == 'exception':return exception_subclass(derived[1], base[1])
    if derived[0] == 'source' and base[0] == 'source':
        owner = derived[1]
        if owner.node.keywords or len(owner.node.bases) > 1 and not owner.source_mro:return None
        return base[1].index in mro_indices(owner)
    if derived[0] == 'source' and base[0] == 'builtin':
        from .native_vendored_guards import has_builtin_base
        if has_builtin_base(emitter.model, derived[1], base[1]):return True
    if derived[0] == 'source' and owner_has_builtin_base(derived[1]):return None
    return False


def owner_has_builtin_base(owner):
    return any(getattr(ancestor, 'base', None) is None and ancestor.node.bases for ancestor in _chain(owner))


def _chain(owner):
    while owner is not None:
        yield owner
        owner = getattr(owner, 'base', None)


def emit_subclass(emitter, node, arguments):
    """issubclass(cls, classinfo) for static builtin, exception and single-inheritance source classes."""
    from .native import _string
    from .native_classes import Expression, domain, ClassUnsupported
    from .native_unions import project, union_kind
    derived, classes = arguments

    def failure(message):
        return emitter.at('Err::<bool,String>(' + _string('TypeError: ' + message) + '.to_owned())', node)

    from .native_context_exceptions import EXCEPTION_CLASS,matches_class

    def check(classes):
        if getattr(classes.kind,'_native_runtime_generic_alias',False):
            return failure('issubclass() argument 2 cannot be a parameterized generic')
        from .native_type_objects import BuiltinClass
        if classes.kind==EXCEPTION_CLASS:
            raise ClassUnsupported(node,'issubclass with a runtime __exit__ exception type as the base requires dynamic exception class hierarchy dispatch',proof='native dynamic exception class info')
        if union_kind(classes.kind):
            return project(classes.kind, classes.code, lambda kind, code: check(Expression(code, kind)))
        if getattr(classes.kind,'_native_runtime_type_union',False):
            return '('+'||'.join('('+check(Expression('()',BuiltinClass(member)))+')' for member in classes.kind.members)+')'
        tag = domain(classes.kind)
        if tag == 'tuple':
            parts = [check(Expression(f'({classes.code}).{index}.clone()', kind)) for index, kind in enumerate(classes.kind.fields)]
            # Each member is checked in order; the first match stops the scan.
            code = 'false'
            for part in reversed(parts):code = 'if ' + part + '{true}else{' + code + '}'
            return '{' + code + '}'
        base = _class_identity(emitter, classes.kind)

        def single(candidate):
            if union_kind(candidate.kind):
                return project(candidate.kind, candidate.code, lambda kind, code: single(Expression(code, kind)))
            if candidate.kind==EXCEPTION_CLASS:
                if base is None:return failure('issubclass() arg 2 must be a class, a tuple of classes, or a union')
                if base[0]=='exception':return matches_class(emitter,candidate.code,base[1])
                if base==('builtin','object'):return 'true'
                return 'false'
            identity = _class_identity(emitter, candidate.kind)
            if identity is None:return failure('issubclass() arg 1 must be a class')
            if base is None:return failure('issubclass() arg 2 must be a class, a tuple of classes, or a union')
            if base[0]=='source' and base[1].typed_dict:
                return failure('TypedDict does not support instance and class checks')
            if (identity[0]=='source' and base[0]=='source' and identity[1] is base[1]
                    and identity[1].node in emitter.model.class_namespaces.local_definitions):
                return 'Rc::ptr_eq(&('+candidate.code+'),&('+classes.code+'))'
            answer = _subclass(emitter, node, identity, base)
            if answer is None:
                raise ClassUnsupported(node, 'issubclass() for this class pair needs multiple-inheritance or builtin-base MRO facts; static single-inheritance, exception and builtin classes are implemented',
                                       types=(('cls', candidate.kind), ('classinfo', classes.kind)), proof='issubclass class hierarchy')
            return str(answer).lower()
        return single(derived)

    return Expression('{let _=(&(' + derived.code + '),&(' + classes.code + '));' + check(classes) + '}', 'bool')
