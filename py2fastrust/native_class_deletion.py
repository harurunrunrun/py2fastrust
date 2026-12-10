"""Delete concrete instance slots and registered indexed deque storage.

The outer Option represents attribute presence. An inner Option may be the
actual Python value None and does not change the deletion presence test.
"""
import ast


def analyze(model,plan,target,environment):
    """Consume supported field or recursive delete targets, preserving order."""
    registry=getattr(model,"class_namespaces",None)
    if registry is not None and registry.analyze_delete(plan,target,environment):return True
    if isinstance(target,(ast.Tuple,ast.List)):
        from .native_annotations import metadata_target
        for child in target.elts:
            metadata_target(model,plan,child,environment)
            if not analyze(model,plan,child,environment):
                if not model.lexical.delete(plan,child,environment):model.namespace.delete(plan,child,environment)
        return True
    if isinstance(target,ast.Subscript):
        from .native_source_items import analyze_delete as source_item_delete
        if source_item_delete(model,plan,target,environment):return True
        from .native_mapping_deletion import analyze as mapping_delete
        from .native_list_deletion import analyze as list_delete
        return (list_delete(model,plan,target,environment)or mapping_delete(model,plan,target,environment)
                or model.deques.indexes.analyze_delete(plan,target,environment))
    if not isinstance(target,ast.Attribute):return False
    from .native_classes import ClassUnsupported,shape
    receiver=model.expression(plan,target.value,environment).root()
    from .native_properties import metadata_guard
    metadata_guard(target,shape(receiver),'deleting')
    if receiver.tag is None and not model.final:return True
    from .native_module_attributes import analyze_delete as module_delete
    if module_delete(model,target,shape(receiver)):return True
    if _default_factory(target,shape(receiver)):
        # defdict_set_default_factory: deleting default_factory stores None.
        from .native_classes import Cell
        model.mappings.defaultdicts.attribute_store(plan,target,receiver,Cell('none'))
        return True
    if receiver.tag!='object':
        raise ClassUnsupported(target,"deleting this attribute needs an object attribute-deletion protocol; this typed path only owns concrete source-instance field slots",types=(("receiver",shape(receiver)),),proof="resolved instance attribute-deletion storage")
    owner=model.classes[receiver.args[0]]
    name=model.resolved_name(plan,target)
    if name.startswith('__')and name.endswith('__'):
        raise ClassUnsupported(target,"deleting this special attribute requires Python's instance-dictionary or special descriptor deletion protocol, which is not implemented for typed field slots",operation='special attribute deletion '+repr(target.attr),proof="instance dictionary and descriptor deletion semantics")
    from .native_cached_property import prepare_delete
    if prepare_delete(model,owner,target,name):return True
    if name in owner.methods:
        raise ClassUnsupported(target,"deleting a method-valued attribute requires instance-dictionary and descriptor lookup precedence; this typed path does not store per-instance method overrides",proof="method descriptor deletion lookup")
    # A never-written field remains an absent Option, so deleting a known
    # missing name raises at runtime rather than silently creating a value.
    model.field(owner,name,target)
    return True


def lower(emitter,target):
    """Capture each receiver once and release its borrow before dropping data."""
    registry=getattr(emitter.model,"class_namespaces",None)
    if registry is not None:
        code=registry.emit_delete(emitter,target)
        if code is not None:return code
    if isinstance(target,(ast.Tuple,ast.List)):
        from .native_class_globals import delete
        pieces=[]
        for child in target.elts:
            code=lower(emitter,child)
            if code is None:
                code=(emitter.model.lexical.emit_delete(emitter,child)
                      if emitter.model.lexical.field_for(child)is not None else delete(emitter,child))
            pieces.append(code)
        return ''.join(pieces)
    if isinstance(target,ast.Subscript):
        from .native_source_items import emit_delete as source_item_delete
        code=source_item_delete(emitter,target)
        if code is not None:return code
        from .native_list_deletion import emit as list_delete
        code=list_delete(emitter,target)
        if code is not None:return code
        from .native_mapping_deletion import emit as mapping_delete
        code=mapping_delete(emitter,target)
        return emitter.model.deques.indexes.emit_delete(emitter,target)if code is None else code
    if not isinstance(target,ast.Attribute):return None
    if _default_factory(target,emitter.kind(target.value)):
        from .native_classes import Expression
        before,owner=emitter.capture(emitter.expression(target.value))
        return '{'+before+emitter.model.mappings.defaultdicts.emit_attribute_store(emitter,target,owner,Expression('()','none'))+'}'
    setup,reference=emitter.reference(target)
    if reference[0]=='module':
        from .native_module_attributes import emit_delete as module_delete
        return module_delete(emitter,target,setup,reference)
    _,receiver,owner,index,_=reference
    return setup+remove_slot(emitter,target,receiver,owner,index)+';'


def remove_slot(emitter,target,receiver,owner,index):
    from .native import _string
    message=_string("AttributeError: '"+owner.node.name+"' object has no attribute '"+emitter.model.resolved_name(emitter.plan,target)+"'")
    removed=emitter.fresh()
    code=('{let '+removed+'={'+receiver.code+'.borrow_mut().field_'+str(index)+'.take()};'
          'if '+removed+'.is_some(){Ok(())}else{Err('+message+'.to_owned())}}')
    return emitter.at(code,target)


def _default_factory(target,kind):
    from .native_class_defaultdicts import is_default
    from .native_types import alternatives
    kinds=alternatives(kind)
    return target.attr=='default_factory'and bool(kinds)and all(is_default(choice)for choice in kinds)
