"""Preselection proofs for values needing the shared typed-frame storage ABI."""
from .native_types import ListType,TupleType,TupleSequenceType,NullableType,MaybeType,UnionType,EmptyType
from .native_key_types import DictType,SetType


def frame_storable(kind):
    """Storage proof only; each consuming operation still proves its protocol."""
    if getattr(kind,'_native_bytearray',False):return True
    if getattr(kind,'_native_array',False):return True
    if isinstance(kind,EmptyType)or kind in {"int","bool","int_bool","float","str","bytes","none","range"}:return True
    if isinstance(kind,(NullableType,MaybeType)):return frame_storable(kind.value)
    if isinstance(kind,ListType):return frame_storable(kind.element)
    if isinstance(kind,TupleSequenceType):return frame_storable(kind.element)
    if isinstance(kind,TupleType):return all(frame_storable(field)for field in kind.fields)
    if isinstance(kind,UnionType):return all(frame_storable(branch)for branch in kind.alternatives)
    if isinstance(kind,(DictType,SetType)):
        from .native_class_mappings import key_supported
        return key_supported(kind.key)and(not isinstance(kind,DictType)or frame_storable(kind.value))
    return getattr(kind,"_native_function_reference",False)or getattr(kind,"_native_class_iterator",False)


def _mutable_list(kind):
    if isinstance(kind,ListType):return True
    if isinstance(kind,TupleSequenceType):return _mutable_list(kind.element)
    if isinstance(kind,(DictType,SetType)):return True
    if isinstance(kind,(NullableType,MaybeType)):return _mutable_list(kind.value)
    if isinstance(kind,TupleType):return any(_mutable_list(field)for field in kind.fields)
    if isinstance(kind,UnionType):return any(_mutable_list(branch)for branch in kind.alternatives)
    return False


def shared_tuple_storage(analysis,unit=None):
    # The ordinary tuple ABI accepts immutable payloads. A solved mutable list
    # payload needs shared handles, also when no class/function syntax is used.
    # The value tuple of a parallel item assignment such as a row swap
    # `a[i], a[j] = a[j], a[i]` is never observable as a tuple; the scalar
    # backend stores each item into its shared container place.
    parallel=set()
    if unit is not None:
        import ast
        def item(part):return isinstance(part,ast.Subscript)and not isinstance(part.slice,ast.Slice)
        for node in ast.walk(unit.tree):
            if(isinstance(node,ast.Assign)and len(node.targets)==1 and isinstance(node.value,ast.Tuple)
               and isinstance(node.targets[0],(ast.Tuple,ast.List))and len(node.targets[0].elts)==len(node.value.elts)
               and all(item(part)for part in(*node.targets[0].elts,*node.value.elts))):
                parallel.add(unit.ordinal(node.value))
    moved=moved_tuples(unit)
    if moved:
        # A moved return tuple may compute non-name fields; they must never
        # carry a list, which only a moved plain local may do.
        import ast
        # Rust builds the fields after a list local moves out, so a computed
        # field must not read a moved list local either.
        for node in ast.walk(unit.tree):
            if not isinstance(node,ast.Tuple)or unit.ordinal(node)not in moved:continue
            computed=[item for item in node.elts if not isinstance(item,ast.Name)]
            if not computed:continue
            lists={item.id for item in node.elts if isinstance(item,ast.Name)
                   and any(_mutable_list(facts.expressions.get(unit.ordinal(item),'int'))for facts in analysis.scopes.values())}
            if any(_mutable_list(facts.expressions[unit.ordinal(item)])for facts in analysis.scopes.values()
                   for item in computed if unit.ordinal(item)in facts.expressions)or any(
                   isinstance(part,ast.Name)and part.id in lists for item in computed for part in ast.walk(item)):
                moved=moved-{unit.ordinal(node)}
    parallel|=moved
    return any(isinstance(kind,(TupleType,TupleSequenceType))and _mutable_list(kind)and frame_storable(kind)
               for facts in analysis.scopes.values()for site,kind in facts.expressions.items()if site not in parallel)


def moved_tuples(unit):
    """Tuple sites whose list payloads move instead of being shared.

    `return a, b` of distinct plain locals ends the frame that owns the lists,
    so moving them keeps their identity. A call of a module function whose
    result is unpacked at once into names, `x, y = f()`, receives such a tuple
    and never exposes it. Any other tuple site producing lists stays shared.
    """
    import ast
    if unit is None:return frozenset()
    cached=getattr(unit,'_native_moved_tuples',None)
    if cached is not None:return cached
    found=set()
    def own(function):
        stack=list(function.body)
        while stack:
            node=stack.pop()
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)):continue
            yield node
            stack.extend(ast.iter_child_nodes(node))
    nested=(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda,ast.Yield,ast.YieldFrom,ast.Await)
    functions={}
    for function in ast.walk(unit.tree):
        if not isinstance(function,ast.FunctionDef):continue
        body=[node for statement in function.body for node in ast.walk(statement)]
        if any(isinstance(node,nested)for node in body):continue
        if any(isinstance(node,ast.Try)and node.finalbody or isinstance(node,(ast.Global,ast.Nonlocal))for node in body):continue
        try:symbols={symbol.name:symbol for symbol in unit.scope_for(function).symbols}
        except (KeyError,AttributeError):continue
        def plain(name):
            symbol=symbols.get(name)
            return symbol is not None and symbol.has('local')and not any(symbol.has(flag)for flag in('parameter','global','nonlocal','free','cell'))
        for node in own(function):
            # Fields that are not names are computed values; the frame
            # selection proves that none of them is a list (shared_tuple_storage).
            names=[item.id for item in node.value.elts if isinstance(item,ast.Name)]if isinstance(getattr(node,'value',None),ast.Tuple)else()
            if(isinstance(node,ast.Return)and isinstance(node.value,ast.Tuple)and names
               and all(not isinstance(item,ast.Starred)for item in node.value.elts)
               and len(set(names))==len(names)
               and all(plain(name)for name in names)):
                found.add(unit.ordinal(node.value))
        if function in unit.tree.body:functions[function.name]=function
    stored={node.id for node in ast.walk(unit.tree)if isinstance(node,ast.Name)and not isinstance(node.ctx,ast.Load)}
    defined=[node.name for node in ast.walk(unit.tree)if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))]
    for node in ast.walk(unit.tree):
        if(isinstance(node,ast.Assign)and len(node.targets)==1 and isinstance(node.targets[0],(ast.Tuple,ast.List))
           and all(isinstance(item,ast.Name)for item in node.targets[0].elts)
           and isinstance(node.value,ast.Call)and isinstance(node.value.func,ast.Name)
           and node.value.func.id in functions and node.value.func.id not in stored and defined.count(node.value.func.id)==1):
            found.add(unit.ordinal(node.value))
    found=frozenset(found)
    try:object.__setattr__(unit,'_native_moved_tuples',found)
    except (AttributeError,TypeError):pass
    return found


def mapping_handles(unit,analysis):
    """Prove storage/key requirements before either emitter is selected."""
    import ast
    from .native_types import immutable
    from .native_key_containers import key_kind
    from .native_class_mappings import key_supported
    for (definition,arguments),facts in analysis.scopes.items():
        if definition is not None and any(isinstance(kind,(DictType,SetType))and frame_storable(kind)for kind in arguments):return True
    kinds={}
    for facts in analysis.scopes.values():
        for site,kind in facts.expressions.items():kinds.setdefault(site,[]).append(kind)
    for choices in kinds.values():
        for kind in choices:
            if isinstance(kind,(DictType,SetType))and frame_storable(kind):
                if not key_kind(kind.key)and key_supported(kind.key):return True
                if isinstance(kind,DictType)and not immutable(kind.value):return True
    from .native_mapping_view_consumers import immediate,ordinary_compatible
    parents = {id(child): parent for parent in ast.walk(unit.tree) for child in ast.iter_child_nodes(parent)}
    compatible=None
    for node in ast.walk(unit.tree):
        if isinstance(node,ast.Call)and isinstance(node.func,ast.Attribute)and node.func.attr in {'keys','items','values'}:
            if any(isinstance(kind,DictType)and frame_storable(kind)for kind in kinds.get(unit.ordinal(node.func.value),())):
                if not immediate(unit,analysis,node,parents):return True
                if compatible is None:compatible=ordinary_compatible(unit,analysis,kinds,parents)
                if not compatible:return True
        if not isinstance(node,ast.Assign):continue
        choices=kinds.get(unit.ordinal(node.value),())
        if not any(isinstance(kind,(DictType,SetType))and frame_storable(kind)for kind in choices):continue
        if len(node.targets)>1:return True
        if isinstance(node.value,ast.Name)and any(isinstance(target,ast.Name)and unit.name_for(target)!=unit.name_for(node.value)for target in node.targets):return True
    return False
