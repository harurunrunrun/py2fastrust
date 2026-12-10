"""Captured operator item calls using the same typed item paths as syntax."""
from dataclasses import dataclass

from .native_types import EMPTY, EmptyType, alternatives


NAMES = frozenset({'getitem', 'setitem', 'delitem'})


@dataclass
class ItemCall:
    result: object
    route: str = ''
    index_node: object = None
    error: str | None = None


def _proxy(kind):
    return getattr(kind, '_native_mapping_view', False) and kind.record.mode == 'proxy'


def analyze(model, plan, node, name, metadata, positional, keywords, environment, factory):
    from .native_classes import ClassUnsupported, shape
    from .native_union_sequences import INTEGRAL, analyze_subscript
    from . import native_source_items
    from .native_arrays import indexed as array_index
    from .native_bytearray import indexed as bytearray_index
    from .native_memoryview import analyze_index as memoryview_index
    from .native_list_deletion import item_storage, check_item_index, invalidate_positions
    from .native_finite_list_writes import IMMUTABLE, analyze as finite_store
    from .native_mapping_deletion import analyze_values as mapping_delete, dictionary
    from .native_slice_objects import SLICE

    count = 3 if name == 'setitem' else 2
    if keywords:
        return ItemCall(factory(EMPTY), error=f'TypeError: _operator.{name}() takes no keyword arguments')
    if len(positional) != count:
        return ItemCall(factory(EMPTY), error=f'TypeError: {name} expected {count} arguments, got {len(positional)}')
    owner, key, *rest = positional
    owner_kind, key_kind = shape(owner), shape(key)
    if owner_kind is None or key_kind is None:
        return ItemCall(factory())
    if isinstance(owner_kind, EmptyType) or isinstance(key_kind, EmptyType) or any(isinstance(shape(part), EmptyType) for part in rest):
        return ItemCall(factory(EMPTY), 'empty')
    index_node = metadata.positional[1].expression if len(metadata.positional) > 1 else None
    if native_source_items.source_owner(model, owner) is not None:
        value = rest[0] if rest else None
        result = native_source_items.analyze(model, plan, node, owner, key, environment, value, slot='__'+name+'__')
        return ItemCall(result if name == 'getitem' else factory('none'), 'source')
    choices = alternatives(owner_kind)
    if name == 'getitem' and all(dictionary(kind) or _proxy(kind) for kind in choices):
        return ItemCall(model.mappings.analyze_item(plan,node,owner,key,environment), 'mapping')
    if name != 'getitem' and all(_proxy(kind) for kind in choices):
        model.exceptions.require(node)
        return ItemCall(factory(EMPTY), error=("TypeError: 'mappingproxy' object does not support item assignment" if rest
                    else "TypeError: 'mappingproxy' object doesn't support item deletion"))
    if SLICE in alternatives(key_kind):
        if name == 'getitem' and key_kind == SLICE:
            from .native_classes import Cell, domain
            tag = domain(owner_kind)
            if tag == 'list':
                return ItemCall(factory('list',(owner.root().args[0],)), 'slice')
            if tag == 'tuple_sequence':
                return ItemCall(Cell('tuple_sequence',(owner.root().args[0],)), 'slice')
            if tag in {'str','bytes','range','bytearray','array'} and len(choices)==1:
                return ItemCall(model.cell_for_kind(owner_kind), 'slice')
        raise ClassUnsupported(node, 'operator.'+name+' with this slice key needs a captured slice read or mutation adapter for the receiver',
                               types=(('receiver',owner_kind),),proof='typed operator slice item protocol')
    memory = model.deques.indexes
    if name == 'getitem':
        mapped = model.mappings.analyze_item(plan,node,owner,key,environment)
        if mapped is not None:return ItemCall(mapped, 'mapping')
        if (result := memory.analyze_read(plan,node,owner,key)) is not None:return ItemCall(result, 'deque')
        if (result := array_index(model,plan,node,owner,key,environment)) is not None:return ItemCall(result, 'array')
        if (result := bytearray_index(model,plan,node,owner,key,environment)) is not None:return ItemCall(result, 'bytearray')
        if (result := memoryview_index(model,plan,node,owner,key)) is not None:return ItemCall(result, 'memoryview')
        result = analyze_subscript(model,plan,node,owner,key,index_node=index_node)
        if result is not None:return ItemCall(result, 'sequence', index_node)
    elif name == 'setitem':
        value = rest[0]
        if all(dictionary(kind) for kind in choices) and model.mappings.analyze_store(plan,node,owner,key,value,environment):
            return ItemCall(factory('none'), 'mapping')
        if memory.analyze_store(plan,node,owner,key,value):return ItemCall(factory('none'), 'deque')
        if array_index(model,plan,node,owner,key,environment,value) is not None:return ItemCall(factory('none'), 'array')
        if bytearray_index(model,plan,node,owner,key,environment,value) is not None:return ItemCall(factory('none'), 'bytearray')
        if memoryview_index(model,plan,node,owner,key,value) is not None:return ItemCall(factory('none'), 'memoryview')
        if finite_store(model,plan,node,owner,key,value,index_node=index_node):return ItemCall(factory('none'), 'sequence')
        if owner.root().tag == 'list' and key_kind in INTEGRAL:
            from .native_list_positions import store
            model.contribute(owner.root().args[0],value,node)
            store(model,owner,index_node,value,node)
            return ItemCall(factory('none'), 'sequence')
    else:
        if all(dictionary(kind) or item_storage(kind) for kind in choices):
            if any(dictionary(kind) for kind in choices):
                mapping_delete(model,plan,node,owner,key)
                return ItemCall(factory('none'), 'mapping')
            if len(choices)==1:
                check_item_index(key,node)
                invalidate_positions(model,owner)
                return ItemCall(factory('none'), 'sequence')
        if memory.analyze_read(plan,node,owner,key) is not None:return ItemCall(factory('none'), 'deque')
        from .native_classes import domain
        if all(domain(kind) in IMMUTABLE for kind in choices):return ItemCall(factory(EMPTY), 'immutable')
    raise ClassUnsupported(node, 'operator.'+name+' needs a typed item protocol for this receiver and index',
                           types=(('receiver',owner_kind),('index',key_kind)),proof='resolved operator item protocol')


def emit(emitter,node,name,record,positional):
    from .native_classes import Expression,shape
    from .native_unions import project
    from .native_class_builtins import _type_name
    from . import native_source_items

    owner,key,*rest=positional
    value=rest[0]if rest else None
    wanted=shape(record.result)
    route=record.route
    if route=='empty':
        abrupt=next(part for part in positional if isinstance(part.kind,EmptyType))
        return Expression('native_empty::<'+emitter.rust_type(wanted)+'>('+abrupt.code+')',wanted)
    if route=='source':return native_source_items.emit(emitter,node,owner,key,wanted,value,slot='__'+name+'__')
    if route=='deque':return emitter.model.deques.indexes.emit(emitter,node,owner,key,wanted,value,deleting=name=='delitem')
    if route=='array':
        from .native_arrays import emit_index
        return emit_index(emitter,node,owner,key,wanted,value)
    if route=='bytearray':
        from .native_bytearray import emit_index
        return emit_index(emitter,node,owner,key,wanted,value)
    if route=='memoryview':
        from .native_memoryview import emit_index
        return emit_index(emitter,node,owner,key,value=value)
    if route=='slice':
        from .native_frame_slices import load_reference
        from .native_slice_objects import bounds
        return load_reference(emitter,('operator_slice',owner,bounds(emitter,key)),node,wanted)
    if route=='immutable':
        def fail(kind,code):
            message='format!("TypeError: \'{}\' object doesn\'t support item deletion",'+_type_name(emitter,Expression(code,kind),node)+')'
            return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+message+')',node)
        return Expression(project(owner.kind,owner.code,fail),wanted)
    if name=='getitem':
        if route=='mapping':return emitter.model.mappings.emit_item(emitter,node,owner,key,wanted)
        from .native_union_sequences import emit_subscript
        return emit_subscript(emitter,node,owner,key,wanted,index_node=record.index_node)
    if name=='setitem':
        if route=='mapping':
            code=emitter.model.mappings.emit_store(emitter,node,owner,key,value)
            return Expression('{'+code+'()}',wanted)
        from .native_finite_list_writes import emit as emit_store
        return emit_store(emitter,node,owner,key,value)
    if route=='mapping':
        from .native_mapping_deletion import emit_values
        return Expression(emit_values(emitter,node,owner,key),wanted)
    from .native_list_deletion import emit_item
    return Expression(emit_item(emitter,node,owner,key),wanted)
