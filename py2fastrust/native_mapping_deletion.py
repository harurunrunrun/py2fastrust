"""Delete typed mapping entries and dispatch mixed mapping/sequence deletions."""
import ast


def dictionary(kind):
    from .native_class_mappings import mapping_kind
    return mapping_kind(kind) and kind.record.category == 'dict'


def requires_frames(unit,analysis):
    from .native_key_types import DictType
    from .native_types import alternatives
    for node in ast.walk(unit.tree):
        if not isinstance(node,ast.Delete):continue
        for target in node.targets:
            for child in ast.walk(target):
                if not isinstance(child,ast.Subscript):continue
                choices=[kind for facts in analysis.scopes.values()
                         if (kind:=facts.expressions.get(unit.ordinal(child.value)))is not None]
                if not choices or any(isinstance(part,DictType)
                                      for kind in choices for part in alternatives(kind)):return True
    return False


def analyze(model,plan,node,environment):
    if not isinstance(node,ast.Subscript)or isinstance(node.slice,ast.Slice):return False
    from .native_classes import shape,ClassUnsupported
    from .native_list_deletion import item_storage
    from .native_types import alternatives
    owner=model.expression(plan,node.value,environment)
    kinds=alternatives(shape(owner))
    if None in kinds and not model.final:
        from .native_guard_flow import AnalysisPending
        raise AnalysisPending()
    from .native_mapping_proxy import proxy
    if kinds and all(proxy(kind)for kind in kinds):
        model.expression(plan,node.slice,environment)
        model.exceptions.require(node)
        model.__dict__.setdefault('mapping_proxy_delete_sites',set()).add((plan.index,id(node)))
        return True
    if not any(dictionary(kind)for kind in kinds):return False
    if not all(dictionary(kind)or item_storage(kind)for kind in kinds):
        raise ClassUnsupported(node,'indexed deletion from mixed mapping/nonmapping receivers needs a native deletion adapter for every alternative',types=(('receiver',shape(owner)),),proof='finite dictionary deletion alternatives')
    index=model.expression(plan,node.slice,environment)
    analyze_values(model,plan,node,owner,index)
    return True


def analyze_values(model,plan,node,owner,index):
    from .native_classes import shape,ClassUnsupported
    from .native_class_mappings import key_supported,key_pending,unhashable_leaf
    from .native_list_deletion import item_storage,check_item_index,invalidate_positions
    from .native_types import alternatives,EmptyType
    kinds=alternatives(shape(owner))
    from .native_function_defaults import check_removal
    check_removal(node,kinds)
    if any(item_storage(kind)for kind in kinds):
        check_item_index(index,getattr(node,'slice',node))
        invalidate_positions(model,owner)
    for kind in alternatives(shape(index)):
        if key_pending(kind)or isinstance(kind,EmptyType)or key_supported(kind)or unhashable_leaf(kind)is not None:continue
        raise ClassUnsupported(node,'this dictionary deletion key needs a floating/custom hash and equality protocol that is not implemented',types=(('key',kind),),proof='dictionary deletion query hash/equality')
    if not hasattr(model,'mapping_delete_sites'):model.mapping_delete_sites={}
    model.mapping_delete_sites[plan.index,id(node)]=(owner,index)
    model.exceptions.require(node)
    return True


def emit(emitter,node):
    if (emitter.plan.index,id(node))in getattr(emitter.model,'mapping_proxy_delete_sites',()):
        from .native_mapping_proxy import immutable_error
        before,owner=emitter.capture(emitter.expression(node.value))
        more,key=emitter.capture(emitter.expression(node.slice))
        return before+more+'let _=(&'+owner.code+',&'+key.code+');'+immutable_error(emitter,node,'deletion')+';'
    if (emitter.plan.index,id(node))not in getattr(emitter.model,'mapping_delete_sites',{}):return None
    before,owner=emitter.capture(emitter.expression(node.value))
    more,key=emitter.capture(emitter.expression(node.slice))
    return before+more+emit_values(emitter,node,owner,key)+';'


def emit_values(emitter,node,owner,key):
    from .native_classes import Expression,shape,ClassUnsupported
    from .native_class_mappings import key_supported,unhashable_leaf,query_type_name,query_canonical
    from .native_list_deletion import emit_item
    from .native_unions import project
    from .native_types import EmptyType
    from .native import _string
    def owner_branch(kind,code):
        if not dictionary(kind):
            return emit_item(emitter,node,Expression(code,kind),key)
        def key_branch(index_kind,index_code):
            current=Expression('('+index_code+').clone()',index_kind)
            if isinstance(index_kind,EmptyType):return 'native_empty::<()>('+index_code+')'
            if not key_supported(index_kind):
                leaf=unhashable_leaf(index_kind)
                if leaf is None:raise ClassUnsupported(node,'dictionary deletion needs a native hash/equality adapter for this key',types=(('key',index_kind),),proof='dictionary deletion hash protocol')
                error='format!("TypeError: cannot use \'{}\' as a dict key (unhashable type: \'{}\')",'+query_type_name(emitter,current,node)+','+_string(leaf)+')'
                return emitter.at('Err::<(),String>('+error+')',node)
            canonical,removed=(emitter.fresh()for _ in range(2))
            query=query_canonical(emitter,current,shape(kind.record.key))
            body='let '+removed+'=match '+query+'{Some('+canonical+')=>('+code+').borrow_mut().delete(&'+canonical+'),None=>false};'
            if kind.record.flavor!='Counter':
                from .native_integer_digit_limits import guard_error_repr
                guard_error_repr(emitter,current,node)
                failure=emitter.at('Err::<(),String>(format!("KeyError: {}",'+emitter.show(current,node,True)+'))',node)
                body+='if !'+removed+'{'+failure+';}'
            return '{'+body+'()}'
        return project(key.kind,key.code,key_branch)
    return project(owner.kind,owner.code,owner_branch)
