"""Registered typed mapping handles over the shared native hash-key storage."""
import ast
from dataclasses import dataclass,field

from .native_types import EMPTY,EmptyType,ListType,TupleType,TupleSequenceType,alternatives,list_type


@dataclass(frozen=True)
class MappingType:
    index:int
    record:object=field(compare=False,hash=False,repr=False)
    _native_reference_cloneable=True
    _native_class_mapping=True

    @property
    def _native_kind_tag(self):return 'class_mapping_'+str(self.index)

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return (shape(self.record.key),shape(self.record.value),*((shape(self.record.default_factory),)if self.record.default_factory is not None else()))


@dataclass
class MappingRecord:
    index:int
    category:str
    node:object
    plan:object
    key:object
    value:object
    operation:str='literal'
    source:object=None
    source_type:object=None
    emitted:bool=False
    flavor:str='dict'
    default_factory:object=None
    pair_rows:dict|None=None

    @property
    def kind(self):return MappingType(self.index,self)


def mapping_kind(kind):return isinstance(kind,MappingType)


def _keys_merge(mappings,plan,node,record,source,environment):
    from .native_dict_keys_protocol import analyze
    return analyze(mappings,plan,node,record,source,environment)


FROZENSET_QUERIES=frozenset({'issubset','issuperset','isdisjoint','__contains__','__len__'})


def _guard_frozenset_method(node,kind):
    from .native_classes import ClassUnsupported
    method=getattr(node.func,'attr',None)
    if method in FROZENSET_QUERIES:return
    if any(mapping_kind(part)and part.record.flavor=='frozenset'for part in alternatives(kind)):
        raise ClassUnsupported(node,f'frozenset method {method!r} would mutate the set or build a new frozenset; only membership, length, iteration, comparisons and subset queries are implemented for frozenset values',types=(('receiver',kind),),proof='frozenset result type')


def optional_key(kind):
    """The key kind of a `None | key` union whose other alternative is one int or text kind, or None.

    Such keys are stored as `Option<canonical>`: None hashes as CPython's
    constant hash(None) and never equals an int or str key.
    """
    from .native_unions import union_kind
    if kind is None or not union_kind(kind):return None
    parts=alternatives(kind)
    rest=[part for part in parts if part!='none']
    if len(rest)!=1 or len(parts)!=2:return None
    return rest[0]if rest[0]in {'int','bool','int_bool','str','bytes'}else None


def key_supported(kind):
    if optional_key(kind)is not None:return True
    from .native_numeric_keys import numeric,common_key
    from .native_unions import union_kind
    if union_kind(kind)and not numeric(kind):
        from .native_numeric_keys import KeyUnionType
        common=common_key(kind)
        if isinstance(common,KeyUnionType):return all(key_supported(family)for family in common.families)
        return common is not None and key_supported(common)
    return (numeric(kind)or isinstance(kind,EmptyType)or kind in {'int','bool','int_bool','str','bytes','none'}
        or isinstance(kind,TupleType)and all(key_supported(child)for child in kind.fields)
        or isinstance(kind,TupleSequenceType)and key_supported(kind.element))


def key_pending(kind):
    if kind is None:return True
    if isinstance(kind,TupleType):return any(key_pending(child)for child in kind.fields)
    if isinstance(kind,TupleSequenceType):return key_pending(kind.element)
    choices=alternatives(kind)
    return len(choices)>1 and any(key_pending(child)for child in choices)


def key_compatible(left,right):
    from .native_numeric_keys import common_key
    if optional_key(left)is not None or optional_key(right)is not None:
        if 'none'in {left,right}:return True
        return key_compatible(optional_key(left)or left,optional_key(right)or right)
    left,right=common_key(left),common_key(right)
    if left is None or right is None:return False
    from .native_numeric_keys import KeyUnionType
    if isinstance(left,KeyUnionType)or isinstance(right,KeyUnionType):
        lefts=left.families if isinstance(left,KeyUnionType)else(left,)
        rights=right.families if isinstance(right,KeyUnionType)else(right,)
        return any(key_compatible(a,b)for a in lefts for b in rights)
    if isinstance(left,EmptyType)or isinstance(right,EmptyType):return False
    from .native_numeric_keys import numeric
    if numeric(left)and numeric(right):return True
    if left==right and left in {'str','bytes','none'}:return True
    from .native_source_hash_keys import object_key
    if object_key(left) or object_key(right):return left == right
    if isinstance(left,TupleType)and isinstance(right,TupleType):
        return len(left.fields)==len(right.fields)and all(key_compatible(a,b)for a,b in zip(left.fields,right.fields))
    if isinstance(left,TupleSequenceType)and isinstance(right,TupleSequenceType):return key_compatible(left.element,right.element)
    return False


def canonical_type(kind):
    from .native_key_types import canonical_tuple
    from .native_numeric_keys import numeric,floating,common_key
    if optional_key(kind)is not None:return 'Option<'+canonical_type(optional_key(kind))+'>'
    kind=common_key(kind)
    from .native_numeric_keys import KeyUnionType
    if isinstance(kind,KeyUnionType):return kind.rust
    if numeric(kind)and floating(kind):return 'NativeNumericKey'
    if isinstance(kind,EmptyType):return 'NativeEmpty'
    if kind in {'int','bool','int_bool'}:return 'NativeInt'
    if kind=='str':return 'NativeText'
    if kind=='bytes':return 'Vec<u8>'
    if kind=='none':return '()'
    from .native_source_hash_keys import object_key
    if object_key(kind):return 'usize'
    if isinstance(kind,TupleType):return canonical_tuple(canonical_type(child)for child in kind.fields)
    if isinstance(kind,TupleSequenceType):return 'Vec<'+canonical_type(kind.element)+'>'
    raise KeyError(kind)


def canonical(emitter,value,*,wanted=None):
    from .native_classes import Expression
    from .native_key_types import canonical_tuple
    from .native_numeric_keys import numeric,floating,common_key,canonical as numeric_canonical
    from .native_unions import project,union_kind
    kind,code=value.kind,value.code
    target=optional_key(kind if wanted is None else wanted)
    if target is not None:
        whole=kind if wanted is None else wanted
        if union_kind(kind):return project(kind,code,lambda child,text:canonical(emitter,Expression('('+text+').clone()',child),wanted=whole))
        if kind=='none':return 'None'
        return 'Some('+canonical(emitter,value,wanted=target)+')'
    wanted=common_key(kind if wanted is None else wanted)
    from .native_numeric_keys import KeyUnionType
    if union_kind(kind)and(isinstance(wanted,KeyUnionType)or not(numeric(wanted)and floating(wanted))):
        return project(kind,code,lambda child,text:canonical(emitter,Expression('('+text+').clone()',child),wanted=wanted))
    if isinstance(wanted,KeyUnionType):
        index=wanted.variant(kind)
        if isinstance(kind,EmptyType):return 'match '+code+'{}'
        return wanted.rust+'::V'+str(index)+'('+canonical(emitter,value,wanted=wanted.families[index])+')'
    if numeric(wanted)and floating(wanted):return numeric_canonical(emitter,value)
    if isinstance(kind,EmptyType):return 'match '+code+'{}'
    if kind in {'int','bool','int_bool'}:return emitter.number(Expression('('+code+').clone()',kind))
    if kind in {'str','bytes'}:return '('+code+').clone()'
    if kind=='none':return '()'
    from .native_source_hash_keys import object_key
    if object_key(kind):
        from .native_value_classes import identity
        return identity(emitter.model, kind, code)
    if isinstance(kind,TupleType)and isinstance(wanted,TupleType):
        return canonical_tuple(canonical(emitter,Expression(f'({code}).{index}.clone()',child),wanted=wanted.fields[index])for index,child in enumerate(kind.fields))
    if isinstance(kind,TupleType)and isinstance(wanted,TupleSequenceType):
        return 'vec!['+','.join(canonical(emitter,Expression(f'({code}).{index}.clone()',child),wanted=wanted.element)for index,child in enumerate(kind.fields))+']'
    if isinstance(kind,TupleSequenceType)and isinstance(wanted,TupleSequenceType):
        item=emitter.fresh()
        return '('+code+').iter().map(|'+item+'|'+canonical(emitter,Expression(item+'.clone()',kind.element),wanted=wanted.element)+').collect::<Vec<_>>()'
    raise KeyError(kind)


def copy_query(emitter,kind):
    from .native_classes import Expression
    key=emitter.fresh()
    return '|'+key+'|'+canonical(emitter,Expression('(*'+key+').clone()',kind))


def query_canonical(emitter,value,wanted):
    """Hash equivalent immutable tuple layouts using the stored key ABI."""
    from .native_classes import Expression
    from .native_numeric_keys import query as numeric_query,common_key
    from .native_unions import project,union_kind
    if optional_key(wanted)is not None:
        if union_kind(value.kind)and value.kind!=wanted:
            return project(value.kind,value.code,lambda kind,code:query_canonical(emitter,Expression('('+code+').clone()',kind),wanted))
        if not key_compatible(value.kind,wanted):return 'None::<'+canonical_type(wanted)+'>'
        return 'Some('+canonical(emitter,value,wanted=wanted)+')'
    wanted=common_key(wanted)
    if union_kind(value.kind):return project(value.kind,value.code,lambda kind,code:query_canonical(emitter,Expression('('+code+').clone()',kind),wanted))
    from .native_numeric_keys import KeyUnionType
    if isinstance(wanted,KeyUnionType):
        index=None if isinstance(value.kind,EmptyType)else wanted.variant(value.kind)
        if index is None:return 'None::<'+wanted.rust+'>'
        return '('+query_canonical(emitter,value,wanted.families[index])+').map('+wanted.rust+'::V'+str(index)+')'
    converted=numeric_query(emitter,value,wanted)
    if converted is not None:return converted
    actual=value.kind;result_type=canonical_type(wanted)
    absent='None::<'+result_type+'>'
    if isinstance(actual,EmptyType)or isinstance(wanted,EmptyType):return absent
    if not isinstance(actual,(TupleType,TupleSequenceType))and not isinstance(wanted,(TupleType,TupleSequenceType)):
        return 'Some('+canonical(emitter,value)+')'if key_compatible(actual,wanted)else absent
    if isinstance(wanted,(TupleType,TupleSequenceType)):
        from .native_tuple_key_queries import tuple_query
        return tuple_query(value,wanted,canonical_type,emitter.fresh,lambda child,target:query_canonical(emitter,child,target))
    return absent


def unhashable_leaf(kind, *, model=None):
    from .native_types import ListType
    if model is not None:
        from .native_dataclasses import unhashable
        dataclass_name = unhashable(model, kind)
        if dataclass_name is not None:return dataclass_name
    if isinstance(kind,ListType):return 'list'
    if mapping_kind(kind):return kind.record.flavor
    if isinstance(kind,TupleType):
        for child in kind.fields:
            result=unhashable_leaf(child, model=model)
            if result is not None:return result
    return None


def query_type_name(emitter,value,node):
    from .native_class_builtins import _type_name
    if mapping_kind(value.kind)and value.kind.record.flavor in {'Counter','defaultdict'}:return '"collections.'+value.kind.record.flavor+'"'
    return _type_name(emitter,value,node)


class Mappings:
    def __init__(self,model):
        self.model=model;self.records=[];self.sites={};self.starred_set_sources={};self.methods={};self.augmented={};self.set_method_algebra={}
        from .native_mapping_views import Views
        self.views=Views(self)
        from .native_class_counters import Counters
        self.counters=Counters(self)
        from .native_class_defaultdicts import DefaultDicts
        self.defaultdicts=DefaultDicts(self)
        from .native_set_methods import SetMethods
        self.set_methods=SetMethods(self)
        from .native_cpython_set_adapters import CPythonSets
        self.cpython_sets=CPythonSets(self)

    def owns(self,kind):
        return mapping_kind(kind)and 0<=kind.index<len(self.records)and self.records[kind.index]is kind.record

    def record(self,plan,node,category,operation='literal',flavor=None,*,identity=None):
        from .native_classes import Cell
        flavor=flavor or category
        key=plan.index,id(node),category,flavor
        if identity is not None:key=(*key,identity)
        if key not in self.sites:
            self.sites[key]=MappingRecord(len(self.records),category,node,plan,Cell(),Cell('none')if category=='set'else Cell(),operation)
            self.sites[key].flavor=flavor
            self.records.append(self.sites[key])
        return self.sites[key]

    def snapshot(self):
        from .native_classes import shape
        return tuple((r.category,r.flavor,shape(r.key),shape(r.value),shape(r.default_factory)if r.default_factory is not None else None)for r in self.records),self.views.snapshot(),self.set_methods.snapshot()

    def default_uninhabited(self):
        from .native_classes import Cell,merge
        self.set_methods.default_empty()
        for record in self.records:
            for value in (record.key,record.value):
                if value is record.value and record.flavor=='defaultdict'and self.defaultdicts.pending_value(record):continue
                if value.root().tag is None:merge(value,Cell(EMPTY),record.node)

    def validate(self,kind,node,seen):
        from .native_classes import ClassUnsupported
        from .native_class_storage import validate
        if not self.owns(kind):raise ClassUnsupported(node,'this dictionary/set handle has no registered allocation family',proof='registered mapping storage ownership')
        marker=('mapping',kind.index)
        if marker in seen:raise ClassUnsupported(node,'these dictionary/set payloads form a recursive ownership layout; cycle-aware typed mapping storage is not implemented',proof='finite mapping layout and cycle-aware lifetime')
        record=kind.record
        validate(record.key,node,self.model.integer,seen=seen|{marker},model=self.model)
        validate(record.value,node,self.model.integer,seen=seen|{marker},model=self.model)
        if record.default_factory is not None:validate(record.default_factory,node,self.model.integer,seen=seen|{marker},model=self.model)
        from .native_classes import shape
        from .native_source_hash_keys import prove as prove_source_key
        if not key_supported(shape(record.key)) and not prove_source_key(self.model, record, shape(record.key), node):
            raise ClassUnsupported(node,'this dictionary/set key family needs a heterogeneous or custom Python hash/equality protocol not implemented by the typed native hash adapter',types=(('key',shape(record.key)),),proof='compatible native hash-key representation')
        self.counters.validate(record,node)

    def add_lifetime_edges(self,edges,targets):
        for record in self.records:
            edges[('mapping',record.index)]={target for child in record.kind._native_owned_kinds if child is not None for target in targets(child)}
        self.views.add_lifetime_edges(edges,targets)

    def contribute_key(self,record,value,node):
        from .native_classes import shape,ClassUnsupported
        kind=shape(value)
        if kind is None:return
        from .native_source_hash_keys import observe, prove as prove_source_key
        source_key = prove_source_key(self.model, record, kind, node)
        if source_key:observe(self.model, record, kind)
        if not source_key and not key_supported(kind)and not(not self.model.final and key_pending(kind)):
            raise ClassUnsupported(node,'this dictionary/set key requires a custom or unhashable key protocol that has no native representation yet',types=(('key',kind),),proof='native hash-key protocol')
        self.model.contribute(record.key,value,node)
        from .native_numeric_keys import record_source
        record_source(self.model,record,value,node)

    def analyze_expression(self,plan,node,environment):
        from .native_classes import Cell
        if isinstance(node,(ast.Dict,ast.Set)):
            record=self.record(plan,node,'dict'if isinstance(node,ast.Dict)else'set')
            if isinstance(node,ast.Dict):
                if any(key is None for key in node.keys):
                    from .native_dict_displays import analyze
                    analyze(self,plan,node,record,environment)
                    return self.model.cell(plan,node,record.kind)
                for key,value in zip(node.keys,node.values):
                    captured=self.model.expression(plan,key,environment)
                    result=self.model.expression(plan,value,environment)
                    self.contribute_key(record,captured,key);self.model.contribute(record.value,result,value)
            else:
                for position,key in enumerate(node.elts):
                    if isinstance(key,ast.Starred):
                        # BUILD_SET then SET_UPDATE: the starred iterable is consumed in display order.
                        value=self.model.expression(plan,key.value,environment)
                        source=self.model.iterators.source(plan,key,value,('set_display_star',position),environment=environment)
                        self.contribute_key(record,self.model.iterators.demand(plan,key,Cell(source),environment),key)
                        self.starred_set_sources[(plan.index,id(key))]=source
                        continue
                    self.contribute_key(record,self.model.expression(plan,key,environment),key)
            return self.model.cell(plan,node,record.kind)
        if isinstance(node,(ast.DictComp,ast.SetComp)):
            record=self.record(plan,node,'dict'if isinstance(node,ast.DictComp)else'set','comprehension')
            from .native_class_comprehensions import analyze
            def contribute(inside,semantic):
                if record.category=='dict':
                    key,value=semantic.elements
                    captured=self.model.expression(plan,key,inside)
                    result=self.model.expression(plan,value,inside)
                    self.contribute_key(record,captured,key);self.model.contribute(record.value,result,value)
                else:self.contribute_key(record,self.model.expression(plan,semantic.element,inside),semantic.element)
                return self.model.cell(plan,node,record.kind)
            return analyze(self.model,plan,node,environment,contribute=contribute)
        return None

    def analyze_builtin(self,plan,node,name,arguments,keywords,environment,factory,*,flavor=None):
        from .native_classes import Cell,ClassUnsupported,shape
        if name not in {'dict','set','frozenset'}:return None
        if len(arguments)>1 or name!='dict'and keywords:
            raise ClassUnsupported(node,'this mapping constructor needs a compatible captured argument binding',proof='mapping constructor signature')
        flavor=flavor or name
        if name=='frozenset':name='set'
        record=self.record(plan,node,name,'constructor',flavor=flavor)
        record.pair_rows=None
        if arguments:
            source=arguments[0]
            from .native_mapping_proxy import mapping_constructor_source
            if name=='dict':source=mapping_constructor_source(self.model,source,node)
            kind=shape(source);record.source=source
            choices=alternatives(kind)
            if choices and all(mapping_kind(choice)for choice in choices):
                for choice in choices:
                    if name=='dict'and choice.record.category!='dict':raise ClassUnsupported(node)
                    self.contribute_key(record,choice.record.key,node)
                    if name=='dict':self.model.contribute(record.value,choice.record.value,node)
            elif name=='dict'and _keys_merge(self,plan,node,record,source,environment):pass
            else:
                record.source_type=self.model.iterators.source(plan,node,source,environment=environment)
                item=self.model.iterators.demand(plan,node,Cell(record.source_type),environment)
                if name=='set':self.contribute_key(record,item,node)
                elif item.root().tag=='tuple'and len(item.root().args)==2:
                    self.contribute_key(record,item.root().args[0],node)
                    self.model.contribute(record.value,item.root().args[1],node)
                else:
                    from .native_mapping_update import analyze_pairs
                    record.pair_rows=analyze_pairs(self.model,plan,node,item,(record.kind,),environment)
        for key,value in keywords:
            self.contribute_key(record,Cell('str'),node);self.model.contribute(record.value,value,node)
        return factory(record.kind)

    def analyze_item(self,plan,node,owner,index,environment):
        from .native_classes import shape,ClassUnsupported
        from .native_mapping_proxy import backing_cell,proxy
        if any(proxy(kind)for kind in alternatives(shape(owner))):owner=backing_cell(self.model,owner,node)
        kinds=alternatives(shape(owner))
        if not any(mapping_kind(kind)for kind in kinds):return None
        if any(not mapping_kind(kind)for kind in kinds):
            from .native_union_sequences import analyze_subscript,branches

            def lookup(record):
                for key in branches(index):
                    self.defaultdicts.analyze_get(plan,node,record,key,environment)
                return record.value

            result=analyze_subscript(self.model,plan,node,owner,index,mapping_lookup=lookup)
            if result is not None:return result
        result=self.model.cell(plan,node)
        for kind in kinds:
            if not mapping_kind(kind)or kind.record.category!='dict':
                raise ClassUnsupported(node,'this mixed mapping receiver needs per-alternative subscript dispatch beyond dictionary handles',proof='mapping subscript receiver alternatives')
            self.defaultdicts.analyze_get(plan,node,kind.record,index,environment)
            self.model.contribute(result,kind.record.value,node)
        return self.model.remember(plan,node,result)

    def analyze_store(self,plan,node,owner,index,value,environment):
        from .native_classes import shape,ClassUnsupported
        kinds=alternatives(shape(owner))
        from .native_mapping_proxy import proxy
        from .native_dataclasses import unhashable
        if any(proxy(kind)for kind in kinds):
            if not all(proxy(kind)for kind in kinds):
                raise ClassUnsupported(node,'storing through a mixed mappingproxy and mutable receiver needs per-receiver write dispatch',proof='finite read-only mappingproxy receiver')
            self.model.exceptions.require(node)
            self.model.remember(plan,node,value)
            return True
        if not any(mapping_kind(kind)for kind in kinds):return False
        for kind in kinds:
            if not mapping_kind(kind)or kind.record.category!='dict':raise ClassUnsupported(node)
            if unhashable(self.model, shape(index)) is not None:
                self.model.exceptions.require(node)
                continue
            if not list_type(shape(index)):
                self.contribute_key(kind.record,index,node)
                self.model.contribute(kind.record.value,value,node)
        self.model.remember(plan,node,value)
        return True

    def analyze_copy(self,plan,node,receiver,*,identity=None):
        from .native_classes import Cell,shape,ClassUnsupported
        kinds=alternatives(shape(receiver))
        records=[kind.record for kind in kinds if mapping_kind(kind)]
        first=records[0]
        same=(len(records)==len(kinds)and all(other.category==first.category and other.flavor==first.flavor
                   and shape(other.key)==shape(first.key)and shape(other.value)==shape(first.value)for other in records))
        if len(kinds)!=1 and(not same or first.flavor not in {'dict','set'}or shape(first.key)is None):
            if not self.model.final and not same:return self.model.cell(plan,node,identity=identity)
            raise ClassUnsupported(node,'copying these mapping alternatives needs a joined destination key/value ABI',proof='mapping copy result representation')
        if identity is None:
            record=self.record(plan,node,first.category,'copy',flavor=first.flavor)
            record.source=receiver
        else:
            # Keep one destination family per original receiver lineage.
            # Loop-carried copies must not manufacture new storage types.
            origin=getattr(first,'captured_copy_origin',first.index)
            identity=(identity,origin)
            record=self.record(plan,node,first.category,'copy',flavor=first.flavor,identity=identity)
            record.captured_copy_origin=origin
            if record.source is None:record.source=Cell()
            self.model.contribute(record.source,receiver,node)
        self.defaultdicts.copy_record(record,first,node)
        for other in records:
            self.contribute_key(record,other.key,node)
            self.model.contribute(record.value,other.value,node)
        return self.model.cell(plan,node,record.kind,identity=identity)

    def analyze_method(self,plan,node,receiver,arguments,keywords,environment):
        from .native_classes import shape,Cell,ClassUnsupported
        from .native_mapping_proxy import backing_cell,proxy,receiver as proxy_receiver
        if any(proxy(kind)for kind in alternatives(shape(receiver))):
            if not proxy_receiver(shape(receiver))or node.func.attr not in {'get','keys','items','values','copy'}:
                raise ClassUnsupported(node,'read-only mappingproxy does not expose this typed method '+repr(node.func.attr),proof='mappingproxy delegated read method')
            receiver=backing_cell(self.model,receiver,node)
        # A point receiver can change adapters on a later analysis visit.
        getattr(self.model,'mapping_update_calls',{}).pop((plan.index,id(node),None),None)
        getattr(self.model,'mapping_pop_calls',{}).pop((plan.index,id(node),None),None)
        key=plan.index,id(node)
        getattr(self.model,'mapping_noargs_errors',{}).pop(key,None)
        if node.func.attr in {'clear','pop','popitem','__delitem__'}:
            from .native_function_defaults import check_removal
            check_removal(node,alternatives(shape(receiver)))
        _guard_frozenset_method(node,shape(receiver))
        from .native_ordered_dict import analyze as analyze_ordered
        ordered=analyze_ordered(self.model,plan,node,receiver,arguments,keywords,environment)
        if ordered is not None:return ordered
        from .native_mapping_missing import analyze as analyze_missing
        missing=analyze_missing(self,plan,node,receiver,arguments,keywords,environment)
        if missing is not None:return missing
        mutated=self.set_methods.analyze(plan,node,receiver,arguments,keywords,environment)
        if mutated is not None:return mutated
        from .native_set_algebra import analyze_method as set_algebra_method
        algebra=set_algebra_method(self.model,plan,node,receiver,arguments,keywords,environment)
        if algebra is not None:return algebra
        counted=self.counters.analyze_method(plan,node,receiver,arguments,keywords,environment)
        if counted is not None:return counted
        view=self.views.analyze(plan,node,receiver,arguments,keywords)
        if view is not None:
            self.methods[(plan.index,id(node))]=(receiver,node.func.attr)
            return view
        from .native_mapping_update import analyze as analyze_update
        updated=analyze_update(self.model,plan,node,receiver,arguments,keywords,environment)
        if updated is not None:return updated
        from .native_mapping_pop import analyze as analyze_pop
        popped_key=analyze_pop(self.model,plan,node,receiver,arguments,keywords)
        if popped_key is not None:return popped_key
        from .native_mapping_popitem import analyze as analyze_popitem
        popped=analyze_popitem(self.model,plan,node,receiver,arguments,keywords)
        if popped is not None:return popped
        kinds=alternatives(shape(receiver))
        if not any(mapping_kind(kind)for kind in kinds):return None
        name=node.func.attr
        from .native_mapping_method_callables import MappingMethod,NOARGS_METHODS,binding_error,supported
        if name in NOARGS_METHODS and (arguments or keywords) and all(supported(kind,name) for kind in kinds):
            errors={kind:binding_error(MappingMethod(kind,name),len(arguments),keywords,direct=True)for kind in kinds}
            self.model.__dict__.setdefault('mapping_noargs_errors',{})[key]=errors
            self.methods[key]=(receiver,name)
            return self.model.cell(plan,node,EMPTY)
        if keywords:raise ClassUnsupported(node,'mapping method keyword argument binding is not implemented for this signature',proof='mapping method argument binding')
        result=self.model.cell(plan,node)
        self.methods[(plan.index,id(node))]=(receiver,name)
        if name=='clear'and not arguments and all(mapping_kind(kind)and kind.record.category=='dict'for kind in kinds):
            return self.model.cell(plan,node,'none')
        if name=='copy'and not arguments:
            return self.analyze_copy(plan,node,receiver)
        if name in {'get','setdefault'}and 1<=len(arguments)<=2:
            for kind in kinds:
                if not mapping_kind(kind)or kind.record.category!='dict':raise ClassUnsupported(node)
                default=arguments[1]if len(arguments)==2 else Cell('none')
                if name=='setdefault':
                    self.contribute_key(kind.record,arguments[0],node)
                    self.model.contribute(kind.record.value,default,node)
                self.model.contribute(result,kind.record.value,node)
                self.model.contribute(result,default,node)
            return result
        if name=='add'and len(arguments)==1:
            for kind in kinds:
                if not mapping_kind(kind)or kind.record.category!='set':raise ClassUnsupported(node)
                if not list_type(shape(arguments[0])):
                    self.contribute_key(kind.record,arguments[0],node)
            return self.model.cell(plan,node,'none')
        if name in {'remove','discard'}and len(arguments)==1:
            from .native_set_methods import deletion_query
            needs_error=False
            for kind in kinds:
                if not mapping_kind(kind)or kind.record.category!='set':raise ClassUnsupported(node)
                stored=shape(kind.record.key)
                for argument in alternatives(shape(arguments[0])):
                    if argument is None or(not self.model.final and(key_pending(argument)or key_pending(stored))):continue
                    operation,_=deletion_query(self.model,kind.record,argument,stored,node)
                    if operation is None:
                        raise ClassUnsupported(node,'set deletion with this argument needs a Python hash/equality adapter that is not implemented',types=(('key',argument),),proof='set deletion query key')
                    needs_error|=operation=='unhashable'
            if needs_error:self.model.exceptions.require(node)
            return self.model.cell(plan,node,'none')
        if name=='pop'and not arguments:
            for kind in kinds:
                if not mapping_kind(kind)or kind.record.category!='set':raise ClassUnsupported(node)
                self.model.contribute(result,kind.record.key,node)
            return result
        raise ClassUnsupported(node,'mapping method '+repr(name)+' needs a native view/mutation/argument protocol not implemented by this adapter',proof='mapping method protocol')

    def rust_type(self,kind):return 'ClassMapping_'+str(kind.index)

    def _starred_set(self,emitter,node,wanted):
        from .native_classes import Expression
        record=wanted.record;record.emitted=True
        owner=emitter.fresh();prefix='let '+owner+'='+self._new(emitter,record)+';'
        target=Expression(owner,wanted)
        for key in node.elts:
            if not isinstance(key,ast.Starred):
                before,item=emitter.capture(emitter.expression(key))
                prefix+=before+self.cpython_sets.insert(emitter,node,target,item)
                continue
            before,value=emitter.capture(emitter.expression(key.value))
            cursor=self.model.iterators.construct(emitter,key,value,kind=self.starred_set_sources[(emitter.plan.index,id(key))])
            setup,cursor=emitter.capture(cursor)
            pulled=self.model.iterators.pull(emitter,key,cursor);item=emitter.fresh()
            prefix+=before+setup+'while let Some('+item+')=('+pulled.code+'){'+self.cpython_sets.insert(emitter,node,target,Expression(item,pulled.kind))+'}'
        return Expression('{'+prefix+owner+'}',wanted)

    def _new(self,emitter,record,*,count=None):
        from .native_classes import shape
        if record.category=='set':return self.cpython_sets.new(emitter,record)
        if record.index in getattr(self.model,'deepcopy_memo_layouts',()):
            return 'Rc::new(RefCell::new(NativeDeepcopyMemo::new()))'
        key,value=shape(record.key),shape(record.value)
        result='Rc::new(RefCell::new(NativeKeyDict::<'+emitter.rust_type(key)+','+emitter.rust_type(value)+','+canonical_type(key)+'>::new()))'
        if record.category=='dict'and self.views.positions_enabled()and isinstance(record.node,ast.Dict):
            from .native_dictionary_positions import literal_presize
            if count is None:count=literal_presize(record.node)
            if count<=5:return result
            owner=emitter.fresh()
            result='{let '+owner+'='+result+';'+emitter.at(owner+'.borrow_mut().presize_literal('+str(count)+')',record.node)+';'+owner+'}'
        return result

    def _set(self,emitter,node,owner,key,value):
        from .native_classes import shape,Expression
        if owner.kind.record.category=='set':return self.cpython_sets.insert(emitter,node,owner,key)
        record=owner.kind.record;wanted=shape(record.key)
        retained=emitter.coerce(Expression('('+key.code+').clone()',key.kind),wanted,node)
        stored=emitter.coerce(Expression('('+value.code+').clone()',value.kind),shape(record.value),node)
        key_name,canonical_name=(emitter.fresh()for _ in range(2))
        return f'let {key_name}:{emitter.rust_type(wanted)}={retained};let {canonical_name}={canonical(emitter,Expression(key_name,wanted))};'+emitter.at(f'{owner.code}.borrow_mut().set({key_name},{canonical_name},{stored})',node)+';'

    def emit_expression(self,emitter,node):
        from .native_classes import Expression
        wanted=emitter.kind(node)
        if not mapping_kind(wanted):return None
        record=wanted.record;record.emitted=True
        if isinstance(node,ast.Set)and any(isinstance(key,ast.Starred)for key in node.elts):return self._starred_set(emitter,node,wanted)
        if isinstance(node,ast.Set):return self.cpython_sets.literal(emitter,node,wanted)
        if isinstance(node,ast.Dict) and any(key is None for key in node.keys):
            from .native_dict_displays import emit
            return emit(self,emitter,node,wanted)
        if isinstance(node,(ast.DictComp,ast.SetComp)):
            from .native_class_comprehensions import Collector,emit
            def append(e,result,semantic):
                if record.category=='dict':
                    key_node,value_node=semantic.elements
                    before,key=e.capture(e.expression(key_node));more,value=e.capture(e.expression(value_node))
                else:
                    before,key=e.capture(e.expression(semantic.element));more='';value=Expression('()','none')
                return before+more+self._set(e,node,Expression(result,wanted),key,value)
            collector=Collector(lambda e,result,kind:f'let {result}={self._new(e,record)};',append,lambda e,result,kind:result)
            return emit(emitter,node,collector=collector)
        owner=emitter.fresh();code=f'let {owner}={self._new(emitter,record)};'
        pairs=zip(node.keys,node.values)if isinstance(node,ast.Dict)else((key,None)for key in node.elts)
        for key_node,value_node in pairs:
            before,key=emitter.capture(emitter.expression(key_node));code+=before
            if value_node is None:value=Expression('()','none')
            else:
                before,value=emitter.capture(emitter.expression(value_node));code+=before
            code+=self._set(emitter,node,Expression(owner,wanted),key,value)
        return Expression('{'+code+owner+'}',wanted)

    def copy_mapping_entries(self,emitter,node,owner,source):
        from .native_classes import Expression,shape
        from .native_unions import project
        def copy(kind,text):
            stable,read,key,value=(emitter.fresh() for _ in range(4))
            body=f'let {stable}=({text}).clone();let {read}={stable}.borrow();'
            if self.views.positions_enabled():
                body+=emitter.at(owner.code+'.borrow_mut().prepare_mapping_seed(&'+read+'.entries)',node)+';'
            body+=f'for ({key},{value})in {read}.entries.iter(){{'
            body+=self._set(emitter,node,owner,Expression(key+'.clone()',shape(kind.record.key)),
                            Expression(value+'.clone()',shape(kind.record.value)))
            return '{'+body+'}}'
        return project(source.kind,source.code,copy)+';'

    def emit_builtin(self,emitter,node,name,arguments,keywords,wanted):
        from .native_classes import Expression,shape,ClassUnsupported
        if name=='frozenset':name='set'
        record=wanted.record;record.emitted=True;owner=emitter.fresh();code=f'let {owner}={self._new(emitter,record)};'
        if arguments:
            source=arguments[0]
            from .native_mapping_proxy import backing
            if name=='dict':source=backing(emitter,source,node)
            choices=alternatives(source.kind)
            if name=='dict' and choices and all(mapping_kind(choice)for choice in choices):
                code+=self.copy_mapping_entries(emitter,node,Expression(owner,wanted),source)
            elif choices and all(mapping_kind(choice)for choice in choices):
                from .native_unions import project,union_kind
                def copy(kind,text):return self.cpython_sets.from_mapping(emitter,node,Expression(owner,wanted),Expression(text,kind))
                code+=(project(source.kind,source.code,copy)if union_kind(source.kind)else copy(source.kind,source.code))+';'
            elif name=='dict'and getattr(self.model,'dict_keys_merges',{}).get((emitter.plan.index,id(node)))is not None:
                from .native_dict_keys_protocol import emit as emit_keys_merge
                code+=emit_keys_merge(self,emitter,node,Expression(owner,wanted),source)
            elif record.pair_rows is not None:
                from .native_mapping_update import emit_pairs
                code+=emit_pairs(emitter,node,Expression(owner,wanted),source,record.source_type,record.pair_rows)
            else:
                setup,iterator=emitter.capture(self.model.iterators.construct(emitter,node,source,kind=record.source_type));code+=setup
                pulled=self.model.iterators.pull(emitter,node,iterator);item=emitter.fresh()
                code+=f'loop{{let Some({item})=({pulled.code})else{{break;}};'
                if name=='set':key=Expression(item,pulled.kind);value=Expression('()','none')
                else:key=Expression(item+'.0',pulled.kind.fields[0]);value=Expression(item+'.1',pulled.kind.fields[1])
                code+=self._set(emitter,node,Expression(owner,wanted),key,value)+'}'
        from .native import _string
        if name=='dict'and keywords and self.views.positions_enabled():
            code+=emitter.at(owner+'.borrow_mut().prepare_keywords('+str(len(keywords))+')',node)+';'
        for key,value in keywords.items():code+=self._set(emitter,node,Expression(owner,wanted),Expression('NativeText::from('+_string(key)+')','str'),value)
        return Expression('{'+code+owner+'}',wanted)

    def emit_item(self,emitter,node,owner,key,wanted):
        from .native_mapping_proxy import backing,proxy
        if any(proxy(kind)for kind in alternatives(owner.kind)):owner=backing(emitter,owner,node)
        if any(not mapping_kind(kind)for kind in alternatives(owner.kind)):
            from .native_classes import ClassUnsupported
            from .native_union_sequences import emit_subscript
            indexed=emit_subscript(
                emitter,node,owner,key,wanted,
                mapping_lookup=lambda mapping,index:self.emit_get(emitter,node,mapping,index,wanted),
            )
            if indexed is None:
                raise ClassUnsupported(node,"no native indexed read for a receiver alternative",proof="mapping subscript receiver alternatives")
            return indexed
        return self.emit_get(emitter,node,owner,key,wanted)

    def emit_get(self,emitter,node,owner,key,wanted,default=None):
        from .native_classes import Expression,shape,ClassUnsupported
        from .native_unions import project,union_kind
        from .native_class_builtins import _error
        if union_kind(owner.kind):
            return Expression(project(owner.kind,owner.code,lambda kind,code:self.emit_get(emitter,node,Expression('('+code+').clone()',kind),key,wanted,default).code),wanted)
        record=owner.kind.record;source_kind=shape(record.key)
        from .native_source_hash_keys import prove as prove_source_key
        if not key_supported(key.kind) and not prove_source_key(self.model, record, key.kind, node):
            from .native_class_builtins import _type_name
            from .native import _string
            leaf=unhashable_leaf(key.kind, model=self.model)
            if leaf is None:raise ClassUnsupported(node,'this dictionary query needs a floating/custom hash and equality adapter that has not been implemented; it cannot be treated as an unhashable value or as a missing key',types=(('key',key.kind),),proof='Python query-key hash/equality protocol')
            return _error(emitter,node,wanted,'format!("TypeError: cannot use \'{}\' as a dict key (unhashable type: \'{}\')",'+query_type_name(emitter,key,node)+','+_string(leaf)+')')
        if default is None:
            if record.flavor=='defaultdict':absent=self.defaultdicts.missing(emitter,node,owner,key,wanted)
            elif record.flavor=='Counter':absent=emitter.coerce(Expression(emitter.literal(0),'int',0),wanted,node)
            else:
                from .native_integer_digit_limits import guard_error_repr
                guard_error_repr(emitter,key,node)
                error='format!("KeyError: {}",'+emitter.show(key,node,True)+')'
                absent=emitter.at(f'Err::<{emitter.rust_type(wanted)},String>({error})',node)
        else:absent=emitter.coerce(default,wanted,node)
        value,found,canonical_name=(emitter.fresh()for _ in range(3))
        query=query_canonical(emitter,key,source_kind)
        lookup=f'{{let {found}=match {query}{{Some({canonical_name})=>{owner.code}.borrow().get(&{canonical_name}).cloned(),None=>None}};{found}}}'
        present=emitter.coerce(Expression(value,shape(record.value)),wanted,node)
        return Expression(f'match {lookup}{{Some({value})=>{present},None=>{absent}}}',wanted)

    def emit_store(self,emitter,node,owner,key,value):
        from .native_classes import Expression
        from .native_unions import project,union_kind
        if union_kind(owner.kind):return project(owner.kind,owner.code,lambda kind,code:'{'+self.emit_store(emitter,node,Expression('('+code+').clone()',kind),key,value)+'}')+';'
        from .native_dataclasses import unhashable
        leaf = 'list' if list_type(key.kind) else unhashable(self.model, key.kind)
        if leaf is not None:
            from .native import _string
            purpose = 'dict key' if owner.kind.record.category == 'dict' else 'set element'
            message = _string(f"TypeError: cannot use '{leaf}' as a {purpose} (unhashable type: '{leaf}')")
            return emitter.at(f'Err::<(),String>({message}.to_owned())',node)+';'
        return self._set(emitter,node,owner,key,value)

    def emit_copy(self,emitter,node,owner,wanted):
        from .native_classes import ClassUnsupported,Expression,shape
        from .native_unions import project,union_kind

        record=wanted.record
        record.emitted=True

        def copy_one(owner):
            key,value=shape(owner.kind.record.key),shape(owner.kind.record.value)
            if hasattr(record,'captured_copy_origin') and (key,value)!=(shape(record.key),shape(record.value)):
                raise ClassUnsupported(node,'captured dictionary copying needs a compatible destination key/value ABI',
                                       proof='mapping copy result representation')
            if record.category=='set':
                copied=emitter.fresh()
                return '{let '+copied+'='+self._new(emitter,record)+';'+self.cpython_sets.merge(emitter,node,Expression(copied,wanted),owner)+copied+'}'
            if record.flavor=='defaultdict':return self.defaultdicts.emit_copy(emitter,node,owner,wanted)
            method='try_constructor_copy'if record.flavor=='Counter'else'try_python_copy'
            from .native_dictionary_copy_places import method as copy_method
            method=copy_method(method,key,value,emitter.model.integer)
            query=copy_query(emitter,key)
            copied=emitter.fresh()
            call=emitter.at(owner.code+'.borrow().'+method+'('+query+')',node)
            return '{let '+copied+'='+call+';Rc::new(RefCell::new('+copied+'))}'

        # Same-layout alternatives (several allocation sites) copy into the joined record.
        code=project(owner.kind,owner.code,lambda kind,text:copy_one(Expression('('+text+').clone()',kind)))if union_kind(owner.kind)else copy_one(owner)
        return Expression(code,wanted)

    def emit_clear(self,owner):
        from .native_classes import Expression
        from .native_unions import project
        return Expression(project(owner.kind,owner.code,lambda kind,text:'{('+text+').borrow_mut().clear();()}'),'none')

    def emit_method(self,emitter,node):
        settled=self.emit_direct_setdefault(emitter,node)
        if settled is not None:return settled
        from .native_ordered_dict import emit as emit_ordered
        ordered=emit_ordered(emitter,node)
        if ordered is not None:return ordered
        from .native_mapping_missing import emit as emit_missing
        missing=emit_missing(emitter,node)
        if missing is not None:return missing
        from .native_set_algebra import emit_method as set_algebra_method
        algebra=set_algebra_method(emitter,node)
        if algebra is not None:return algebra
        from .native_mapping_pop import emit as emit_pop
        popped_key=emit_pop(emitter,node)
        if popped_key is not None:return popped_key
        from .native_mapping_update import emit as emit_update
        updated=emit_update(emitter,node)
        if updated is not None:return updated
        from .native_mapping_popitem import emit as emit_popitem
        popped=emit_popitem(emitter,node)
        if popped is not None:return popped
        mutated=self.set_methods.emit(emitter,node)
        if mutated is not None:return mutated
        counted=self.counters.emit_method(emitter,node)
        if counted is not None:return counted
        from .native_classes import Expression,shape
        from .call_semantics import normalize_call
        if (emitter.plan.index,id(node))not in self.methods:return None
        from .native_user_containers import data_value
        setup,owner=emitter.capture(data_value(emitter.expression(node.func.value)));arguments=[]
        for argument in normalize_call(node).evaluation_order:
            before,value=emitter.capture(emitter.expression(argument.expression));setup+=before;arguments.append(value)
        wanted=emitter.kind(node);name=node.func.attr
        from .native_mapping_proxy import backing,receiver as proxy_receiver
        if proxy_receiver(owner.kind):owner=backing(emitter,owner,node)
        errors=getattr(emitter.model,'mapping_noargs_errors',{}).get((emitter.plan.index,id(node)))
        if errors is not None:
            from .native_class_builtins import _error
            from .native_unions import project
            from .native import _string
            code=project(owner.kind,owner.code,lambda kind,text:_error(emitter,node,wanted,_string(errors[kind])+'.to_owned()').code)
            return Expression('{'+setup+code+'}',wanted)
        failure=getattr(emitter.model,'view_binding_errors',{}).get((emitter.plan.index,id(node)))
        if failure is not None:
            from .native import _string
            return Expression('{'+setup+emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+_string(failure)+'.to_owned())',node)+'}',wanted)
        if getattr(wanted,'_native_mapping_view',False):code=self.views.emit(emitter,node,owner,wanted)
        elif name=='copy':code=self.emit_copy(emitter,node,owner,wanted).code
        elif name=='add':code='{'+self.emit_store(emitter,node,owner,arguments[0],Expression('()','none'))+'()}'
        elif name=='clear':code=self.emit_clear(owner).code
        elif name in {'remove','discard'}:
            from .native_set_methods import emit_deletion
            from .native_unions import project
            code=project(owner.kind,owner.code,lambda kind,text:
                         emit_deletion(self,emitter,node,Expression(text,kind),arguments[0],remove=name=='remove'))
        elif name=='pop':
            from .native_unions import project,union_kind
            def branch(kind,text):
                from .native_numeric_keys import observe_set
                observe_set(emitter,kind,node)
                item=emitter.fresh();taken=emitter.at('('+text+').borrow_mut().pop()',node)
                return '{let '+item+'='+taken+';'+emitter.coerce(Expression(item,shape(kind.record.key)),wanted,node)+'}'
            code=project(owner.kind,owner.code,branch)if union_kind(owner.kind)else branch(owner.kind,owner.code)
        else:
            default=arguments[1]if len(arguments)==2 else Expression('()','none')
            if name=='get':code=self.emit_get(emitter,node,owner,arguments[0],wanted,default).code
            else:
                from .native_unions import union_kind,project
                key=arguments[0]
                def branch(kind,text):
                    captured=Expression('('+text+').clone()',kind);value=emitter.fresh();record=kind.record
                    lookup=emitter.fresh()
                    query=query_canonical(emitter,key,shape(record.key));canonical_name=emitter.fresh()
                    found=f'{{let {lookup}=match {query}{{Some({canonical_name})=>{captured.code}.borrow().get(&{canonical_name}).cloned(),None=>None}};{lookup}}}'
                    present=emitter.coerce(Expression(value,shape(record.value)),wanted,node)
                    return 'match '+found+'{Some('+value+')=>'+present+',None=>{'+self.emit_store(emitter,node,captured,key,default)+emitter.coerce(default,wanted,node)+'}}'
                code=project(owner.kind,owner.code,branch)if union_kind(owner.kind)else branch(owner.kind,owner.code)
        return Expression('{'+setup+code+'}',wanted)

    def emit_direct_setdefault(self,emitter,node):
        from .native_classes import Expression,shape
        from .native_mapping_method_callables import MappingMethod
        from .native_physical_list_builtins import static_builtin
        from .native_unobserved_set_order import total_key

        method=node.func
        if (not isinstance(method,ast.Attribute) or method.attr!='setdefault' or len(node.args)!=2
                or node.keywords or any(isinstance(argument,ast.Starred) for argument in node.args)):
            return None
        analyzed=getattr(self.model,'mapping_method_calls',{}).get((emitter.plan.index,id(node)),())
        if len(analyzed)!=1:
            return None
        receiver=emitter.kind(method.value)
        if (not mapping_kind(receiver) or receiver.record.flavor!='dict'
                or next(iter(analyzed))!=MappingMethod(receiver,'setdefault')):
            return None
        key_node,default_node=node.args
        key_kind=shape(receiver.record.key)
        value_kind=shape(receiver.record.value)
        if (not total_key(key_kind) or emitter.kind(key_node)!=key_kind
                or emitter.kind(default_node)!=value_kind):
            return None
        if (not isinstance(default_node,ast.Call) or default_node.args or default_node.keywords
                or not isinstance(default_node.func,ast.Name)):
            return None
        factory=default_node.func.id
        if factory not in {'set','list','dict'} or not static_builtin(self.model,emitter.plan,default_node.func,factory):
            return None
        if factory=='list' and type(value_kind) is ListType:
            value=f'class_list(Vec::<{emitter.rust_type(value_kind.element)}>::new())'
        elif mapping_kind(value_kind) and value_kind.record.flavor==factory:
            value_kind.record.emitted=True
            value=self._new(emitter,value_kind.record)
        else:
            return None
        receiver_setup,owner=emitter.capture(emitter.expression(method.value))
        key_setup,key=emitter.capture(emitter.expression(key_node))
        hashed=emitter.fresh()
        query=canonical(emitter,key)
        lookup=emitter.at(f'{owner.code}.borrow_mut().set_default_with({key.code},{hashed},||{value})',node)
        wanted=emitter.kind(node)
        value_name=emitter.fresh()
        result=emitter.coerce(Expression(value_name,value_kind),wanted,node)
        return Expression('{'+receiver_setup+key_setup+f'let {hashed}={query};let {value_name}={lookup};{result}'+'}',wanted)

    def truth(self,emitter,value):
        return '{let value=!('+value.code+').borrow().is_empty();value}'

    def sorted_element(self,source,key,node):
        from .native_classes import Cell,shape,ClassUnsupported
        kinds=alternatives(shape(source))
        if not kinds or not all(mapping_kind(kind)for kind in kinds):return None
        if any(kind.record.category=='set'and not self.cpython_sets.owns(kind)for kind in kinds)and shape(key)!='none':
            raise ClassUnsupported(node,'a callable sorting key would expose set traversal and tie order; only proved key=None sorting is supported for typed sets',proof='order-insensitive set consumption')
        result=Cell()
        for kind in kinds:self.model.contribute(result,kind.record.key,node)
        return result

    def sorted_values(self,emitter,node,source,element):
        from .native_classes import Expression,shape,ClassUnsupported
        from .native_unions import project,union_kind
        def branch(kind,code):
            key=emitter.fresh();value=emitter.coerce(Expression(key+'.clone()',shape(kind.record.key)),element,node)
            entries='.entries().map(|('+key+',_,_)|'if kind.record.category=='set'else'.entries.iter().map(|('+key+',_)|'
            return '('+code+').borrow()'+entries+value+').collect::<Vec<'+emitter.rust_type(element)+'>>()'
        return project(source.kind,source.code,branch)if union_kind(source.kind)else branch(source.kind,source.code)

    def show(self,emitter,value,node):
        from .native_classes import Expression,shape,ClassUnsupported
        record=value.kind.record
        if record.flavor=='defaultdict':return self.defaultdicts.show(emitter,value,node)
        if record.flavor=='Counter':return self.counters.show(emitter,value,node)
        if record.flavor=='OrderedDict':
            from .native_ordered_dict import show
            return show(emitter,value,node)
        if record.category=='set':
            from .native_numeric_keys import observe_set
            observe_set(emitter,value.kind,node)
            key,read,text=(emitter.fresh()for _ in range(3))
            shown=emitter.show(Expression(key+'.clone()',shape(record.key)),node,True)
            empty,shell=('"set()"','"{{{}}}"')if record.flavor!='frozenset'else('"frozenset()"','"frozenset({{{}}})"')
            owner=emitter.fresh()
            # Bind the owner first: a cloned temporary would end before the borrow is used.
            return '{let '+owner+'=('+value.code+').clone();let '+read+'='+owner+'.borrow();let '+text+'=if '+read+'.is_empty(){'+empty+'.to_owned()}else{format!('+shell+','+read+'.entries().map(|('+key+',_,_)|'+shown+').collect::<Vec<_>>().join(", "))};'+text+'}'
        before,value=emitter.capture(Expression('('+value.code+').clone()',value.kind))
        key,item,read=(emitter.fresh()for _ in range(3))
        a=emitter.show(Expression(key+'.clone()',shape(record.key)),node,True)
        b=emitter.show(Expression(item+'.clone()',shape(record.value)),node,True)
        from .native_wide_ints import contains as contains_wide
        if contains_wide(shape(record.key))or contains_wide(shape(record.value)):
            # Wide integer text can raise; a plain loop propagates the error.
            parts=emitter.fresh()
            return ('{'+before+f'let {read}={value.code}.borrow();let mut {parts}=Vec::new();'
                    f'for ({key},{item}) in {read}.entries.iter(){{{parts}.push(format!("{{}}: {{}}",{a},{b}));}}'
                    f'format!("{{{{{{}}}}}}",{parts}.join(", "))'+'}')
        return '{'+before+f'let {read}={value.code}.borrow();format!("{{{{{{}}}}}}",{read}.entries.iter().map(|({key},{item})|format!("{{}}: {{}}",{a},{b})).collect::<Vec<_>>().join(", "))'+'}'

    def comparison(self,emitter,operator,left,right,node):
        from .native_classes import Expression,shape,ClassUnsupported
        viewed=self.views.comparison(emitter,operator,left,right,node)
        if viewed is not None:return viewed
        if getattr(right.kind,'_native_mapping_view',False)and isinstance(operator,(ast.In,ast.NotIn)):
            code=self.views.contains(emitter,node,left,right)
            return '!('+code+')'if isinstance(operator,ast.NotIn)else code
        if not mapping_kind(right.kind):return None
        record=right.kind.record
        if isinstance(operator,(ast.In,ast.NotIn)):
            from .native_source_hash_keys import prove as prove_source_key
            if mapping_kind(left.kind)and left.kind.record.category=='set'and record.category=='set':
                from .native_cpython_set_adapters import frozenset_disjoint
                if not frozenset_disjoint(shape(record.key)):
                    raise ClassUnsupported(node,'mutable-set membership needs a frozenset fallback whose equality against this stored key family is not proved',types=(('stored key',shape(record.key)),),proof='set-query frozenset hash/equality fallback')
                # Both original operands are already captured by the comparison
                # emitter. CP's mutable-set fallback hashes retained entries and
                # cannot equal any key in this callback-free closed family.
                code='false'
            elif not key_supported(left.kind) and not prove_source_key(self.model, record, left.kind, node):
                from .native_class_builtins import _type_name
                from .native import _string
                leaf=unhashable_leaf(left.kind, model=self.model)
                if leaf is None:raise ClassUnsupported(node,'this dictionary/set membership key needs a floating/custom Python hash/equality adapter that is not implemented',types=(('key',left.kind),),proof='Python membership-key hash/equality protocol')
                purpose='dict key'if record.category=='dict'else'set element'
                message='"TypeError: cannot use \'{}\' as a '+purpose+' (unhashable type: \'{}\')"'
                code=emitter.at('Err::<bool,String>(format!('+message+','+query_type_name(emitter,left,node)+','+_string(leaf)+'))',node)
            else:
                key=emitter.fresh();query=query_canonical(emitter,left,shape(record.key))
                lookup=self.cpython_sets.query(emitter,node,right,left)if record.category=='set'else'match '+query+'{Some('+key+')=>'+right.code+'.borrow().contains(&'+key+'),None=>false}'
                code='{let value='+lookup+';value}'
            return '!('+code+')'if isinstance(operator,ast.NotIn)else code
        if mapping_kind(left.kind)and isinstance(operator,(ast.Is,ast.IsNot)):
            code='Rc::ptr_eq(&'+left.code+','+'&'+right.code+')'if left.kind==right.kind else'false'
            return '!('+code+')'if isinstance(operator,ast.IsNot)else code
        from .native_counter_algebra import comparison as counter_comparison
        counted=counter_comparison(emitter,operator,left,right,node)
        if counted is not None:return counted
        equal=self._dict_equal(emitter,operator,left,right,node)
        if equal is not None:return equal
        from .native_set_algebra import comparison as set_comparison
        return set_comparison(emitter,operator,left,right,node)

    def _dict_equal(self,emitter,operator,left,right,node):
        """dict_richcompare ==/!= (dict_equal): equal sizes, then every left key found with an equal value."""
        from .native_classes import Expression,shape,domain,ClassUnsupported
        from .native_float_identity import search_equal
        from .native_types import alternatives
        if not isinstance(operator,(ast.Eq,ast.NotEq)):return None
        if not all(mapping_kind(side.kind)and side.kind.record.category=='dict'for side in(left,right)):return None
        if all(side.kind.record.flavor=='OrderedDict'for side in(left,right)):
            raise ClassUnsupported(node,'comparing two OrderedDict values requires order-sensitive pair equality',proof='OrderedDict ordered equality')
        for side in(left,right):
            value=shape(side.kind.record.value)
            if value is not None and any(domain(choice)=='object'for choice in alternatives(value)):
                raise ClassUnsupported(node,'comparing dictionaries of source instances needs __eq__ dispatch with the dict mutation check; builtin values are implemented',proof='dict equality protocol')
        a,b,items,key,item,found,canonical_name,label=(emitter.fresh()for _ in range(8))
        key_kind=shape(left.kind.record.key);value_kind=shape(left.kind.record.value)
        query=query_canonical(emitter,Expression(key,key_kind),shape(right.kind.record.key))
        test=search_equal(emitter,Expression(item+'.clone()',value_kind),Expression(found+'.clone()',shape(right.kind.record.value)),node)
        code=('{let '+a+'=('+left.code+').clone();let '+b+'=('+right.code+').clone();'
              # The same dict compares every value with itself: identity makes each comparison true.
              +('if Rc::ptr_eq(&'+a+',&'+b+'){true}else 'if left.kind==right.kind else'')+
              'if '+a+'.borrow().len()!='+b+'.borrow().len(){false}else{'
              'let '+items+':Vec<_>='+a+'.borrow().entries.iter().map(|('+key+','+item+')|('+key+'.clone(),'+item+'.clone())).collect();'
              "'"+label+':{for ('+key+','+item+') in '+items+'.iter(){'
              'let '+found+'=match '+query+'{Some('+canonical_name+')=>'+b+'.borrow().get(&'+canonical_name+').cloned(),None=>None};'
              'let Some('+found+')='+found+" else{break '"+label+' false;};'
              'if !('+test+"){break '"+label+' false;}}true}}}')
        return '!('+code+')'if isinstance(operator,ast.NotEq)else code

    def runtime(self,emitter):
        from .native_classes import shape
        if not self.records:return self.cpython_sets.runtime()
        from .native_ordered_entries import ORDERED_HELPERS,POSITIONED_HELPERS
        from .native_key_containers import HELPERS,BIG_HASH
        from .native_constraint_lowering import EMPTY_HELPERS
        dictionaries=any(record.category=='dict'for record in self.records)
        result=[POSITIONED_HELPERS if self.views.positions_enabled()else ORDERED_HELPERS,HELPERS]if dictionaries else[]
        tuple_runtime=getattr(self.model,'materialized_tuple',False)or any(plan.reachable and getattr(plan,'variadic_element',None)is not None for plan in self.model.plans)
        if not tuple_runtime and not any(record.emitted and isinstance(shape(record.element),EmptyType)for record in self.model.iterators.records):result.append(EMPTY_HELPERS)
        if self.model.integer=='bigint'and dictionaries:result.append(BIG_HASH)
        deepcopy_memos=getattr(self.model,'deepcopy_memo_layouts',())
        if deepcopy_memos:
            from .native_deepcopy_memo import RUNTIME as memo_runtime
            result.append(memo_runtime)
        for record in self.records:
            if record.index in deepcopy_memos:
                result.append(f'type ClassMapping_{record.index}=Rc<RefCell<NativeDeepcopyMemo>>;')
                continue
            key,value=shape(record.key),shape(record.value)
            payload=self.cpython_sets.payload(emitter,record)if record.category=='set'else self.defaultdicts.owner_type(record)if record.flavor=='defaultdict'else'RefCell<NativeKeyDict<'+emitter.rust_type(key)+','+emitter.rust_type(value)+','+canonical_type(key)+'>>'
            result.append('type ClassMapping_'+str(record.index)+'=Rc<'+payload+'>;')
        result.append(self.defaultdicts.runtime(emitter))
        result.append(self.views.runtime(emitter))
        result.append(self.cpython_sets.runtime())
        result.append(self.counters.runtime())
        from .native_mapping_method_callables import runtime as mapping_method_runtime
        result.append(mapping_method_runtime(self.model,emitter))
        from .native_mapping_popitem import runtime as popitem_runtime
        result.append(popitem_runtime(self.model))
        from .native_ordered_dict import runtime as ordered_runtime
        result.append(ordered_runtime(self.model))
        return '\n'.join(result)
