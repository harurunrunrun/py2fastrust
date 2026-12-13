"""Finite shared list shapes and their identity-preserving native operations.

Every nested list remains an Rc handle. Copying a list copies its outer vector
and clones element handles; it never copies the referenced inner containers.
"""
import ast

from .native import _Expression
from .native_types import ListType,TupleType,TupleSequenceType,NullableType,UnionType,immutable,reference_cloneable


def shared_element(kind,*,allow_unresolved=False):
    """Kinds whose Clone implementation preserves Python element identity."""
    if kind is None:return allow_unresolved
    # The existing immutable ClassRange carrier can cross typed frame/storage
    # boundaries; its unsupported object-identity protocols remain diagnostics.
    if kind=="range":return True
    if reference_cloneable(kind):return True
    if isinstance(kind,(ListType,TupleSequenceType)):return shared_element(kind.element,allow_unresolved=allow_unresolved)
    if isinstance(kind,TupleType):return all(shared_element(field,allow_unresolved=allow_unresolved)for field in kind.fields)
    if isinstance(kind,NullableType):return shared_element(kind.value,allow_unresolved=allow_unresolved)
    if isinstance(kind,UnionType):return all(shared_element(value,allow_unresolved=allow_unresolved)for value in kind.alternatives)
    from .native_classes import InstanceType
    return isinstance(kind,InstanceType)


def contains_cell(parent,child):
    """Read existing type links without modifying their union-find parents."""
    child=child.root();pending=list(parent.root().args);seen=set()
    while pending:
        current=pending.pop()
        if not hasattr(current,"root"):continue
        current=current.root()
        if current is child:return True
        if id(current)not in seen:
            seen.add(id(current));pending.extend(current.args)
    return False


def check_merge(left,right,node):
    if left is right:return
    if contains_cell(left,right)or contains_cell(right,left):
        from .native_classes import ClassUnsupported
        raise ClassUnsupported(node,"this storage flow would create a recursive list/tuple element layout; recursive shared values need a recursive typed representation and cycle-aware memory management, which this native class path does not implement",proof="finite nested storage layout and cycle-aware lifetime")


def validate(cell,node,integer,*,field_value=False,seen=frozenset(),model=None):
    from .native_classes import ClassUnsupported,Model
    from .native_types import EmptyType
    cell=cell.root()
    if getattr(cell.tag,'_native_tuple_record',False):
        if id(cell)in seen:raise ClassUnsupported(node,'recursive NamedTuple storage requires cycle-aware tuple layout/lifetime support',proof='finite named tuple storage')
        for child in cell.args:validate(child,node,integer,field_value=field_value,seen=seen|{id(cell)},model=model)
        return
    if isinstance(cell.tag,EmptyType):return
    if cell.tag in Model.INTRINSICS:return
    if getattr(cell.tag,'_native_slice_object',False):return
    if getattr(cell.tag,'_native_caught_exception',False):return
    from .native_chain_map import ChainMapType
    if isinstance(cell.tag,ChainMapType):
        for layer in cell.tag.layers:model.mappings.validate(layer,node,seen)
        return
    from .native_contextlib import ManagerType
    if isinstance(cell.tag,ManagerType):
        marker=('contextlib',cell.tag.index)
        if marker in seen:raise ClassUnsupported(node,'recursive contextlib manager payload requires cycle-aware storage',proof='finite contextlib payload')
        validate(cell.tag.record.entry,node,integer,seen=seen|{marker},model=model)
        return
    if getattr(cell.tag,'_native_class_deque',False):
        model.deques.validate(cell.tag,node,seen)
        return
    if getattr(cell.tag,'_native_mapping_view',False):
        model.mappings.views.validate(cell.tag,node,seen)
        return
    if getattr(cell.tag,"_native_class_mapping",False):
        model.mappings.validate(cell.tag,node,seen)
        return
    if getattr(cell.tag,"_native_class_iterator",False):
        registry=getattr(model,"iterators",None)
        if registry is None or not registry.owns(cell.tag):
            raise ClassUnsupported(node,"this iterator value is not owned by the current typed iterator registry; its payload and lifetime edges have no matching family proof",proof="registered typed iterator payload and ownership graph")
        return
    if getattr(cell.tag,"_native_bound_mapping_method",False):
        model.mappings.validate(cell.tag.receiver,node,seen)
        return
    if getattr(cell.tag,"_native_stored_reference",False):return
    if id(cell)in seen:
        raise ClassUnsupported(node,"recursive nested element storage needs cycle-aware layout/lifetime management, which is not implemented",proof="finite nested storage layout")
    if cell.tag is None or cell.tag not in Model.DATA:
        raise ClassUnsupported(node,"the class frame's field/result kind has no resolved native stored-value representation; storage for this value or escaping stream/callable has not been implemented",types=(("value",cell),),proof="resolved stored class-frame value")
    # Instance leaves are already ClassHandle Rc values. Model.run validates
    # the complete instance/list ownership graph before checking these fields;
    # nested handles are cloned, never recursively copied into their parents.
    seen=seen|{id(cell)}
    if cell.tag in {"list","tuple_sequence"}:
        validate(cell.args[0],node,integer,seen=seen,model=model)
    elif cell.tag in {"tuple","union"}:
        for value in cell.args:validate(value,node,integer,field_value=field_value,seen=seen,model=model)


def validate_instance_graph(model):
    """Rc storage admits acyclic instance ownership, without claiming a GC."""
    from .native_classes import ClassUnsupported,InstanceType,shape
    from .native_types import MaybeType,TupleSequenceType,DequeType
    def owned_instances(kind,seen):
        if isinstance(kind,InstanceType):
            yield kind.name
        elif isinstance(kind,(ListType,TupleSequenceType,DequeType)):
            yield from owned_instances(kind.element,seen)
        elif isinstance(kind,(NullableType,MaybeType)):
            yield from owned_instances(kind.value,seen)
        elif isinstance(kind,TupleType):
            for child in kind.fields:yield from owned_instances(child,seen)
        elif isinstance(kind,UnionType):
            for child in kind.alternatives:yield from owned_instances(child,seen)
        else:
            # Descriptor payloads use stable family records. Do not recursively
            # expand the same family when its source itself contains a handle.
            key=id(getattr(kind,"record",kind))
            if key in seen:return
            owned=getattr(kind,"_native_owned_kinds",())
            for child in owned:yield from owned_instances(child,seen|{key})
    graph={}
    for name,owner in model.classes.items():
        if not owner.used:continue
        found=set();seen=set();pending=[field.cell for field in owner.fields.values()]
        while pending:
            cell=pending.pop().root()
            if id(cell)in seen:continue
            seen.add(id(cell))
            if cell.tag=="object":found.add(cell.args[0])
            else:
                found.update(owned_instances(shape(cell),set()))
                pending.extend(value for value in cell.args if hasattr(value,"root"))
        graph[name]=found
    from .native_class_gc import admit
    collected=admit(model,graph)
    done=set()
    def visit(name,path):
        if name in path:
            cycle=path[path.index(name):]+(name,)
            if all(member in collected for member in cycle):return
            raise ClassUnsupported(model.classes[name].node,"the class storage types permit a reference cycle ("+" -> ".join(model.display_name(value)for value in cycle)+"); this native path has no proof that those allocations remain acyclic and no cycle-aware collector for shared instance/list handles",operation="instance/list storage graph",proof="acyclic shared instance ownership or cycle-aware memory management")
        if name in done:return
        for target in graph.get(name,()):visit(target,path+(name,))
        done.add(name)
    for name in graph:visit(name,())


def mismatched_list_tuple(left,right):
    tuples=(TupleType,TupleSequenceType)
    return (isinstance(left,ListType)and isinstance(right,tuples)
            or isinstance(right,ListType)and isinstance(left,tuples))


def comparison(emitter,operator,left,right,node):
    """Built-in shared-container protocols; user object equality stays identity."""
    from .native_classes import ClassUnsupported,has_float_payload
    lists=isinstance(left.kind,ListType)and isinstance(right.kind,ListType)
    tuples=(isinstance(left.kind,TupleType)or isinstance(right.kind,TupleType))and not(immutable(left.kind)and immutable(right.kind))
    if not lists and not tuples:return None
    if has_float_payload(left.kind)or has_float_payload(right.kind):
        raise ClassUnsupported(node,"container comparison with floating payloads needs Python's element identity shortcuts, including repeated NaN objects; that identity representation is not implemented",types=(("left",left.kind),("right",right.kind)),proof="floating element identity during container comparison")
    if isinstance(operator,(ast.Eq,ast.NotEq)):
        if lists:
            a,b,x,y=(emitter.fresh()for _ in range(4))
            test=emitter.comparison(ast.Eq(),_Expression(f"{x}.clone()",left.kind.element),_Expression(f"{y}.clone()",right.kind.element),node)
            code=(f"{{let {a}=({left.code}).clone();let {b}=({right.code}).clone();"
                  f"{a}.borrow().len()=={b}.borrow().len()&&{a}.borrow().iter().zip({b}.borrow().iter()).all(|({x},{y})|{test})}}")
        elif isinstance(left.kind,TupleType)and isinstance(right.kind,TupleType):
            if len(left.kind.fields)!=len(right.kind.fields):code="false"
            else:
                values=[emitter.comparison(ast.Eq(),_Expression(f"({left.code}).{i}.clone()",a),_Expression(f"({right.code}).{i}.clone()",b),node)
                        for i,(a,b)in enumerate(zip(left.kind.fields,right.kind.fields))]
                code="&&".join(f"({value})"for value in values)or"true"
        else:code="false"
        return f"!({code})"if isinstance(operator,ast.NotEq)else code
    if isinstance(operator,(ast.Lt,ast.LtE,ast.Gt,ast.GtE)):
        order=ordering(emitter,left,right,node,operator=operator)
        variants={ast.Lt:"Less",ast.LtE:"Less|std::cmp::Ordering::Equal",ast.Gt:"Greater",ast.GtE:"Greater|std::cmp::Ordering::Equal"}
        return f"matches!({order},std::cmp::Ordering::{variants[type(operator)]})"
    return None


def ordering(emitter,left,right,node,*,operator=None):
    """Order typed leaves, reporting reached incompatibilities in rich comparisons."""
    from .native_classes import ClassUnsupported,domain
    a,b=left.kind,right.kind
    if operator is not None:
        from .native_unions import project,union_kind
        if union_kind(a):
            return project(a,left.code,lambda kind,code:
                ordering(emitter,_Expression(code,kind,owned=False),right,node,operator=operator))
        if union_kind(b):
            return project(b,right.code,lambda kind,code:
                ordering(emitter,left,_Expression(code,kind,owned=False),node,operator=operator))
        from .native_types import EmptyType
        empty=next((value for value in (left,right)if isinstance(value.kind,EmptyType)),None)
        if empty is not None:return f"native_empty::<std::cmp::Ordering>({empty.code})"
    numeric={"int","bool","int_bool"}
    if a in numeric and b in numeric:
        return f"({emitter.number(left)}).cmp(&({emitter.number(right)}))"
    if a==b and a in {"str","bytes"}:return f"({left.code}).cmp(&({right.code}))"
    if a==b=="none":return "std::cmp::Ordering::Equal"
    from .native_fractions import FRACTION,RATIONALS,_borrow_rational
    if FRACTION in {a,b}and {a,b}<=RATIONALS:
        # Fraction == and < agree with one total order over rationals.
        return f"NativeFraction::compare({_borrow_rational(emitter,left)},{_borrow_rational(emitter,right)})"
    if isinstance(a,ListType)and isinstance(b,ListType):
        first,second,read_a,read_b,x,y,result,step=(emitter.fresh()for _ in range(8))
        nested=ordering(emitter,_Expression(f"{x}.clone()",a.element),_Expression(f"{y}.clone()",b.element),node,operator=operator)
        return (f"{{let {first}=({left.code}).clone();let {second}=({right.code}).clone();"
                f"let {read_a}={first}.borrow();let {read_b}={second}.borrow();let mut {result}=std::cmp::Ordering::Equal;"
                f"for ({x},{y})in {read_a}.iter().zip({read_b}.iter()){{let {step}={nested};"
                f"if {step}!=std::cmp::Ordering::Equal{{{result}={step};break;}}}}"
                f"if {result}==std::cmp::Ordering::Equal{{{read_a}.len().cmp(&{read_b}.len())}}else{{{result}}}}}")
    if isinstance(a,TupleType)and isinstance(b,TupleType):
        result=f"{len(a.fields)}_usize.cmp(&{len(b.fields)}_usize)"
        for i in reversed(range(min(len(a.fields),len(b.fields)))):
            step=emitter.fresh()
            nested=ordering(emitter,_Expression(f"({left.code}).{i}.clone()",a.fields[i]),_Expression(f"({right.code}).{i}.clone()",b.fields[i]),node,operator=operator)
            result=f"{{let {step}={nested};if {step}!=std::cmp::Ordering::Equal{{{step}}}else{{{result}}}}}"
        return result
    # These different builtin families also compare unequal, so reaching
    # this pair always tries the original ordering relation.
    if operator is not None and domain(a)!=domain(b):
        from .native_union_sequences import ordering_error
        error=ordering_error(emitter,operator,left,right,node,result='std::cmp::Ordering')
        if error is not None:return error
    raise ClassUnsupported(node,"lexicographic shared-container ordering needs a non-fallible Python comparator for these leaf types; custom object ordering, mixed unorderable alternatives and floating identity/NaN ordering are not implemented here",types=(("left",a),("right",b)),proof="non-fallible built-in element ordering")
