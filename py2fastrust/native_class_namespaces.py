"""Typed class namespaces keyed by official definition and binding owners.

Class references capture the defining module. Typed namespace slots represent
module-owned class publications. Inert function-local class bodies need no
namespace slots, so each execution can produce a fresh class reference.
"""
import ast
from dataclasses import dataclass

from .native_module_linking import QualifiedName,ClassReferenceType


class ClassNamespaceName(QualifiedName):
    _native_class_namespace_field=True


@dataclass
class ClassMember:
    owner: object
    name: str
    key: object
    plan: object=None
    function_cell: object=None
    descriptor: str="function"
    observed: bool=False
    property_slot_written: bool=False
    property_slot_deleted: bool=False
    data_slot_optional: bool=False

    @property
    def optional_slot(self):
        return self.data_slot_optional or self.property_slot_deleted or self.property_slot_written and self.plan is None

    @property
    def dynamic_slot(self):
        return self.data_slot_optional or self.property_slot_deleted or self.property_slot_written


class ClassNamespaces:
    @staticmethod
    def special_name(name):return name.startswith('__')and name.endswith('__')
    def __init__(self,model):
        self.model=model
        self.unit=model.unit
        self.bindings={binding.node:binding for binding in self.unit.bindings}
        self.owners={}
        self.scopes={}
        self.keys={}
        self.parents={}
        self.local_definitions={}
        self.local_definition_boundaries=set()
        self.members={}
        self.name_reads={}
        self.attribute_reads={}
        self.instance_reads={}
        self.own_names={}
        self.read_owners={}
        self.property_accessors={}
        from .native_named_tuples import NamedTuples
        self.named_tuples=NamedTuples(self)

    def key(self,owner,name):
        number=self.unit.module_numbers[owner.module_name]
        ordinal=self.unit.ordinal(owner.node)
        return ClassNamespaceName(f"\0module:{number}:\0class:{ordinal}:{name}",owner.module_name,name)

    def member(self,owner,name):
        identity=owner.index,name
        result=self.members.get(identity)
        if result is None:
            from .native_class_inheritance import inherited_member
            result=inherited_member(self,owner,name)or ClassMember(owner,name,self.key(owner,name))
            self.members[identity]=result
        return result

    def lookup(self,owner,name):
        """The member ``name`` resolves to on ``owner`` (its MRO), or None; never invents one."""
        owner=getattr(owner,'layout_source',owner)
        result=self.members.get((owner.index,name))
        if result is None and getattr(owner,'base',None)is not None:
            from .native_class_inheritance import defined_in_chain
            if defined_in_chain(self,owner,name):result=self.member(owner,name)
        return result

    def shadow_data_member(self,owner,base,node):
        from .native_class_inheritance import _ancestors
        from .native_classes import ClassUnsupported

        name=base.name
        if base.plan is not None or self.special_name(name):
            raise ClassUnsupported(node,'writing this inherited descriptor needs dynamic subclass descriptor binding; ordinary class data can be shadowed',
                                   proof='subclass descriptor shadowing')
        member=ClassMember(owner,name,self.key(owner,name),data_slot_optional=True)
        self.members[owner.index,name]=member
        # A descendant that previously resolved directly to the base now
        # visits the new optional slot before continuing to that base.
        stale=[key for key,cached in self.members.items()
               if key[1]==name and cached is base and key[0]!=base.owner.index
               and owner in _ancestors(self.owners[key[0]])]
        for key in stale:
            del self.members[key]
        return member

    def field(self,member,node):
        namespace=self.model.namespace
        namespace.incoming.setdefault(member.key,{})
        namespace.active.add(member.key)
        return namespace.refresh(member.key,node)

    def lookup_chain(self,member,node):
        """Look through the base slots that an absent shadowing slot can expose."""
        yield member
        if not member.optional_slot:return
        from .native_classes import ClassUnsupported
        parent=getattr(member.owner,'base',None)
        while parent is not None:
            inherited=self.lookup(parent,member.name)
            if inherited is None:return
            if inherited.plan is not None and inherited.descriptor!='property':
                raise ClassUnsupported(node,'an absent class attribute can expose an inherited method; binding this fallback method is not implemented',proof='bound method fallback in a live class lookup chain')
            yield inherited
            parent=getattr(inherited.owner,'base',None)

    def chain_value(self,member,node):
        from .native_aot_callables import function_kind
        from .native_classes import Cell, ClassUnsupported, shape
        from .native_named_tuple_descriptors import FieldDescriptor
        from .native_partial import PartialMethod
        from .native_source_descriptors import candidate as source_descriptor
        from .native_types import alternatives

        result=Cell()
        for candidate in self.lookup_chain(member,node):
            value=self.field(candidate,node)
            kind=shape(value)
            if member.data_slot_optional and (source_descriptor(self.model,kind) or any(
                    function_kind(part) and part.definitions or isinstance(part,(PartialMethod,FieldDescriptor))
                    for part in alternatives(kind))):
                raise ClassUnsupported(node,'an absent class attribute can expose a non-property descriptor; binding it through the optional class slot is not implemented',
                                       types=(('class attribute',kind),),proof='descriptor binding in a live class lookup chain')
            self.model.namespace.contribute(result,value,node,force=True)
        return result

    def contribute(self,member,value,node,role="store"):
        self.model.namespace.incoming.setdefault(member.key,{})[(role,self.unit.ordinal(node))]=value
        return self.field(member,node)

    def register(self,owner,parent=None):
        self.owners[owner.index]=owner
        self.scopes[self.unit.scope_for(owner.node).ordinal]=owner
        self.keys[id(owner.node)]=self.model.class_key(owner)
        scope=self.unit.scope_for(owner.node).ordinal
        annotations={self.unit.ordinal(statement.target) for statement in ast.walk(owner.node)
                     if isinstance(statement,ast.AnnAssign) and statement.value is None and isinstance(statement.target,ast.Name)}
        own=self.__dict__.setdefault('own_names',{})[owner.index]={binding.name for binding in self.unit.bindings
                                          if binding.owner==scope and binding.role in {'definition','store','delete','import'}
                                          and binding.node not in annotations}
        for name in own:self.member(owner,name)
        if parent is not None:self.parents[owner.index]=parent

    def defer_member(self,plan,node,receiver):
        from .native_classes import InstanceType,shape
        from .native_types import alternatives
        if self.model.final:return
        for kind in alternatives(shape(receiver)):
            if not isinstance(kind,InstanceType):continue
            owner=self.model.classes[kind.name]
            member=self.lookup(owner,self.model.resolved_name(plan,node))
            if member is None:continue
            from .native_dataclasses import instance_field
            if instance_field(self.model,owner,member):continue
            pending=member.descriptor=='pending'or member.descriptor=='property'and not hasattr(member,'property_cell')
            pending|=member.plan is None and shape(self.field(member,node))is None
            if pending:
                from .native_guard_flow import AnalysisPending
                raise AnalysisPending()

    def nested_key(self,owner,node):
        name=self.model.resolved_name(owner.body_plan or self.model.module,node)
        result=self.member(owner,name).key
        self.keys[id(node)]=result
        return result

    def discover_local_definitions(self):
        for node in self.model.iter_nodes():
            if not isinstance(node,ast.ClassDef):
                continue
            row=self.bindings[self.unit.ordinal(node)]
            if self.unit.scopes[row.scope].kind!='function':
                continue
            if (row.owner!=row.scope or node.bases or node.keywords or node.decorator_list or node.type_params
                    or not all(isinstance(statement,ast.Pass) or isinstance(statement,ast.Expr)
                               and isinstance(statement.value,ast.Constant)
                               and (isinstance(statement.value.value,str) or statement.value.value is Ellipsis)
                               for statement in node.body)):
                self.local_definition_boundaries.add(node)
                continue
            key=f"\0local-class:{self.unit.ordinal(node)}:{node.name}"
            owner=self.model.discover_class(node,key)
            self.local_definitions[node]=owner

    def bind_local_definition(self,plan,node,environment):
        from .native_classes import Cell,ClassUnsupported
        if node in self.local_definition_boundaries:
            raise ClassUnsupported(node,'this function-local class needs per-execution class namespace storage; a plain local class with an inert body is supported',
                                   proof='independent local class publication')
        owner=self.local_definitions.get(node)
        if owner is None:return False
        self.model.bind_name(plan,node,Cell(ClassReferenceType(owner.index)),environment)
        return True

    def register_child(self,owner,node,child):
        from .native_classes import Cell
        member=self.member(owner,self.model.resolved_name(self.model.module,node))
        self.contribute(member,Cell(ClassReferenceType(child.index)),node,"class_definition")

    def receiver_kind(self,owner,node):
        from .native_class_descriptors import DEFERRED_RECEIVER,receiver_kind
        if owner.index in self.named_tuples.records:return DEFERRED_RECEIVER
        return receiver_kind(self,owner,node)

    def register_method(self,owner,name,plan):
        from .native_classes import Cell
        member=self.member(owner,name)
        member.plan=plan
        member.function_cell=Cell("function",(self.unit.ordinal(plan.node),))
        return member

    def register_property_accessor(self,owner,name,node):
        from .native_classes import Cell
        from .native_property_decorators import Update,accessor_index
        index=accessor_index(node)
        if index is None or self.member(owner,name).descriptor not in {'pending','property'}:
            return False
        plan=self.model.function(node,owner)
        callback=Cell('function',(self.unit.ordinal(node),))
        self.property_accessors[node]=Update(index,plan,callback)
        return True

    def method_definition(self,caller,node):
        update=self.property_accessors.get(node)
        if update is not None:return update.plan
        return caller.class_body.methods.get(self.model.resolved_name(caller,node))

    @classmethod
    def class_statement(cls,node):
        if isinstance(node,ast.If):
            from .native_classes import ClassUnsupported
            for statement in (*node.body,*node.orelse):
                for target in ast.walk(statement):
                    if (isinstance(target,ast.Name) and isinstance(target.ctx,(ast.Store,ast.Del))
                            and cls.special_name(target.id)):
                        raise ClassUnsupported(target,'conditional class-body publication of '+repr(target.id)+
                                               ' needs the optional special slot and its builtin fallback',
                                               proof='conditional special-class slot binding')
            return all(cls.class_statement(statement) for statement in (*node.body,*node.orelse))
        return isinstance(node,(ast.Assign,ast.AnnAssign,ast.AugAssign,ast.Delete,ast.Expr,ast.Pass,ast.Import,ast.ImportFrom))

    def local_member(self,plan,node):
        binding=self.bindings.get(self.unit.ordinal(node))
        owner=self.scopes.get(binding.owner)if binding is not None else None
        if owner is None or plan.class_body is not owner:return None
        return self.member(owner,binding.name)

    def bind_name(self,plan,node,value,environment):
        member=self.local_member(plan,node)
        if member is None:return False
        self.named_tuples.local_store_guard(member.owner,member.name,node)
        from .native_source_display import bind_alias
        if member.name=='__slots__':
            from .native_class_slots import declare
            if declare(self.model,member.owner,node):
                self.model.remember(plan,node,value)
                return True
        if self.special_name(member.name)and member.name!='__match_args__'and not bind_alias(self,plan,node,value):
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,f"class-body metadata assignment {member.name!r} requires its compiler/metaclass namespace validation; that metadata protocol is not implemented",proof="class compiler metadata initialization and validation")
        if member.plan is not None and not self.special_name(member.name):
            if member.descriptor!='function':
                from .native_classes import ClassUnsupported
                raise ClassUnsupported(node,'this class-body write replaces a decorated descriptor; versioned property/method descriptor presence and instance lookup updates are not implemented',proof='raw decorated descriptor replacement')
            member.function_slot_writes=True
        self.contribute(member,value,node)
        environment[member.name]=value
        environment.definite.add(member.name)
        self.model.remember(plan,node,value)
        return True

    def fallback(self,owner,name,node):
        namespace=self.model.namespace
        key=self.unit.global_name(owner.module_name,name)
        if name in namespace.builtin_names and key not in self.model.module_linker.implicit_values:
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,f"class-local name {name!r} may fall back to a module or builtin object; capturing this LOAD_NAME builtin fallback is not implemented",proof="definite module binding or captured builtin fallback for class-local lookup")
        namespace.incoming.setdefault(key,{})
        namespace.active.add(key)
        return key,namespace.refresh(key,node)

    def read_name(self,plan,node,environment):
        if(plan.class_body is not None and self.special_name(node.id)
                and node.id not in {'__name__','__file__','__package__','__cached__'}):
            from .native_source_display import method_read
            from .native_classes import ClassUnsupported
            if not method_read(self,plan,node,environment):
                raise ClassUnsupported(node,f"class-body metadata reference {node.id!r} requires the compiler-initialized class namespace and its metadata lookup protocol; that protocol is not implemented",proof="class compiler metadata initialization and lookup")
        member=self.local_member(plan,node)
        if member is None:return None
        if member.plan is not None and member.descriptor not in {"function","property"}:
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,f"reading this descriptor as a bare class-body value needs its raw descriptor-object carrier; class and instance attribute binding are supported, but storing the raw {member.descriptor} descriptor is not implemented",proof="raw class-body descriptor object identity")
        self.field(member,node)
        if member.plan is not None:self.observe_method(member,node)
        local=environment.get(member.name)
        definite=member.name in getattr(environment,"definite",environment)
        fallback=None
        if local is None or not definite:
            key,value=self.fallback(member.owner,member.name,node)
            fallback=key
            if local is None:local=value
            else:
                joined=self.model.namespace.join_values(local,value,node,member.key,"class_name_fallback")
                if joined is not None:local=joined
        self.name_reads[(plan.index,id(node))]=(member,fallback)
        return self.model.remember(plan,node,local)

    def observe_method(self,member,node):
        member.observed=True
        if member.descriptor in {'property','pending'}:return
        provider=getattr(self.model,"callable_cells",None)
        if provider is not None:provider.used.add(provider.definition(member.plan))
        if not getattr(member,'source_function_alias',False):
            self.contribute(member,member.function_cell,member.plan.node,"method_definition")

    def definition_event(self,plan,node,environment):
        if plan.class_body is None:return
        owner=plan.class_body
        name=self.model.resolved_name(plan,node)
        member=self.member(owner,name)
        if isinstance(node,ast.ClassDef):
            from .native_classes import Cell
            child=self.model.classes[self.model.definition_name(node)]
            value=Cell(ClassReferenceType(child.index))
            self.contribute(member,value,node,"class_definition")
        elif (update:=self.property_accessors.get(node)) is not None:
            from .native_property_decorators import publish
            value=publish(self.model,plan,node,update)
            member.property_cell=value
            self.contribute(member,value,node,'property_definition')
        else:
            from .native_class_descriptors import analyze_definition
            analyze_definition(self,plan,node,member,environment)
            value=member.property_cell if member.descriptor=='property'else member.function_cell
            if member.observed:self.observe_method(member,node)
        environment[name]=value
        environment.definite.add(name)

    def prepare_definition(self,plan,node,environment):
        if isinstance(node,ast.ClassDef):
            from .native_class_inheritance import prepare_base
            if not prepare_base(self.model,plan,node,environment):
                self.named_tuples.prepare_definition(plan,node,environment)
            from .native_dataclasses import prepare_definition as prepare_dataclass
            prepare_dataclass(self.model,plan,node,environment)
            return
        if plan.class_body is None or not isinstance(node,ast.FunctionDef):return
        update=self.property_accessors.get(node)
        if update is not None:
            from .native_property_decorators import capture
            capture(self.model,plan,node,update,environment)
            return
        from .native_class_descriptors import prepare_definition
        member=self.member(plan.class_body,self.model.resolved_name(plan,node))
        prepare_definition(self,plan,node,member,environment)

    def emit_prepare_definition(self,emitter,node):
        if isinstance(node,ast.ClassDef):
            from .native_class_inheritance import emit_base
            from .native_dataclasses import emit_prepare_definition as emit_dataclass
            return (emit_base(emitter,node)or self.named_tuples.emit_prepare_definition(emitter,node))+emit_dataclass(emitter,node)
        if emitter.plan.class_body is None or not isinstance(node,ast.FunctionDef):return ""
        if node in self.property_accessors:
            from .native_property_decorators import emit_capture
            return emit_capture(emitter,node)
        from .native_class_descriptors import emit_prepare_definition
        member=self.member(emitter.plan.class_body,self.model.resolved_name(emitter.plan,node))
        return emit_prepare_definition(self,emitter,node,member)

    def descriptor_receiver(self,kind,name):
        from .native_classes import InstanceType
        if isinstance(kind,InstanceType):owners=(self.model.classes[kind.name],)
        else:owners=tuple(self.owners[choice.definition]for choice in self.class_choices(kind))
        for owner in owners:
            member=self.lookup(owner,name)
            if member is None:continue
            if (member.plan is not None and member.descriptor!='function'
                    or getattr(member,'function_slot_writes',False)
                    or name in owner.fields and owner.fields[name].written):
                return True
        return False

    def class_choices(self,kind):
        from .native_types import alternatives
        choices=alternatives(kind)
        return choices if choices and all(isinstance(choice,ClassReferenceType)for choice in choices)else ()

    def pure_attribute(self,value,name,node):
        from .native_classes import shape,Cell
        from .native_class_slots import check_class_access
        choices=self.class_choices(shape(value))
        if not choices:return None
        result=Cell()
        for choice in choices:
            check_class_access(self.model,self.owners[choice.definition],name,node)
            member=self.member(self.owners[choice.definition],name)
            if name=='_field_defaults':self.named_tuples.demand_defaults_mapping(member.owner,node)
            if member.dynamic_slot:
                self.model.namespace.contribute(result,self.chain_value(member,node),node,force=True)
                continue
            value=member.function_cell if member.plan is not None and not getattr(member,"function_slot_writes",False)else self.field(member,node)
            self.model.namespace.contribute(result,value,node,force=True)
        return result

    def analyze_attribute(self,plan,node,receiver,environment):
        from .native_classes import Cell,shape,InstanceType
        receiver_kind=shape(receiver)
        if isinstance(receiver_kind,InstanceType):
            owner=self.model.classes[receiver_kind.name]
            member=self.lookup(owner,self.model.resolved_name(plan,node))
            if member is None or member.plan is not None and member.descriptor=="function":return None
            from .native_dataclasses import instance_field
            if instance_field(self.model,owner,member):return None
            self.check_metadata(member,node)
            if member.plan is not None:
                self.observe_method(member,node)
                from .native_class_descriptors import analyze_member
                value=analyze_member(self,plan,node,member,receiver,environment,actual=owner)
                if value is None:return None
            else:
                value=self.chain_value(member,node) if member.data_slot_optional else self.field(member,node)
                from .native_source_descriptors import analyze as descriptor_get
                observed=descriptor_get(self,plan,node,value,receiver,owner,environment)
                if observed is not None:value=observed
            field=owner.fields.get(member.name)
            written=field is not None and field.written
            if written:
                result=Cell()
                self.model.namespace.contribute(result,value,node,force=True)
                self.model.namespace.contribute(result,field.cell,node,force=True)
                value=result
            self.attribute_reads[(plan.index,id(node))]=(member,)
            self.instance_reads[(plan.index,id(node))]=written
            self.__dict__.setdefault('read_owners',{})[(plan.index,id(node))]=(owner.index,)
            return self.model.remember(plan,node,value)
        from .native_class_inheritance import analyze_union_instance_attribute
        union=analyze_union_instance_attribute(self,plan,node,receiver_kind,environment)
        if union is not None:return union
        from .native_class_metadata import analyze as analyze_class_metadata
        metadata=analyze_class_metadata(self,plan,node,receiver_kind)
        if metadata is not None:return metadata
        choices=self.class_choices(receiver_kind)
        if not choices:return None
        result=Cell()
        records=[]
        from .native_class_slots import check_class_access
        for choice in choices:
            check_class_access(self.model,self.owners[choice.definition],self.model.resolved_name(plan,node),node)
            member=self.member(self.owners[choice.definition],self.model.resolved_name(plan,node))
            self.named_tuples.class_member_guard(member.owner,member.name,node)
            if member.name=='_field_defaults':self.named_tuples.demand_defaults_mapping(member.owner,node)
            from .native_dataclasses import class_member_guard as dataclass_member_guard
            dataclass_member_guard(self.model,member.owner,member.name,node)
            if getattr(member,'source_binding_deleted',False):
                from .native_classes import ClassUnsupported
                raise ClassUnsupported(node,'class function attribute '+repr(member.name)+' is deleted during class publication; reading that removed function slot through its class reference is not implemented',proof='deleted class function attribute lookup')
            self.check_metadata(member,node)
            if member.dynamic_slot:
                self.model.namespace.contribute(result,self.chain_value(member,node),node,force=True)
                records.append(member)
                continue
            if member.plan is not None:
                self.observe_method(member,node)
                from .native_class_descriptors import analyze_member
                value=analyze_member(self,plan,node,member,receiver,environment,actual=self.owners[choice.definition])
                if value is None:value=self.field(member,node)
            else:
                value=self.field(member,node)
                from .native_source_descriptors import analyze as descriptor_get
                observed=descriptor_get(self,plan,node,value,None,self.owners[choice.definition],environment)
                if observed is not None:value=observed
            self.model.namespace.contribute(result,value,node,force=True)
            records.append(member)
        self.attribute_reads[(plan.index,id(node))]=tuple(records)
        self.__dict__.setdefault('read_owners',{})[(plan.index,id(node))]=tuple(choice.definition for choice in choices)
        return self.model.remember(plan,node,result)

    def assign_attribute(self,plan,node,receiver,value,environment):
        from .native_classes import shape,ClassUnsupported
        from .native_class_slots import check_class_access
        choices=self.class_choices(shape(receiver))
        if not choices:return False
        for choice in choices:
            owner=self.owners[choice.definition]
            from .native_class_inheritance import guard_namespace_mutation
            guard_namespace_mutation(owner,node)
            if owner.node in self.local_definitions:
                raise ClassUnsupported(node,'mutating a function-local class attribute needs storage specific to each class creation',
                                       proof='independent local class namespace updates')
            name=self.model.resolved_name(plan,node)
            check_class_access(self.model,owner,name,node)
            member=self.member(owner,name)
            if member.owner is not owner:
                member=self.shadow_data_member(owner,member,node)
            from .native_abc import guard_write
            guard_write(member.owner, member.name, node)
            from .native_properties import PropertyType
            from .native_types import alternatives
            property_slot=(member.descriptor=='property'
                           or any(isinstance(kind,PropertyType)for kind in alternatives(shape(self.field(member,node))))
                           or any(isinstance(kind,PropertyType)for kind in alternatives(shape(value))))
            self.named_tuples.class_member_guard(member.owner,member.name,node,writing=True)
            from .native_dataclasses import class_member_guard as dataclass_member_guard
            dataclass_member_guard(self.model,member.owner,member.name,node)
            self.check_metadata(member,node)
            if property_slot:
                if self.special_name(member.name)or member.plan is not None and member.descriptor!='property':
                    raise ClassUnsupported(node,'replacing a method or special slot with a property requires its runtime descriptor-slot update protocol',proof='mutable special or method descriptor lookup')
                member.property_slot_written=True
            elif member.plan is not None:
                if member.descriptor!='function'or self.special_name(member.name):
                    raise ClassUnsupported(node,"rebinding this decorated/special class descriptor requires its runtime descriptor-slot update protocol",proof="mutable special or decorated class descriptor")
                member.function_slot_writes=True
            self.contribute(member,value,node,"attribute_store")
        self.model.remember(plan,node,value)
        return True

    @staticmethod
    def check_metadata(member,node):
        from .native_classes import ClassUnsupported
        from .native_module_linking import ANNOTATION_METADATA
        if ClassNamespaces.special_name(member.name)and member.plan is None:
            raise ClassUnsupported(node,f"class attribute {member.name!r} requires its Python class/annotation metadata descriptor; that metadata protocol is not implemented",proof="class metadata descriptor semantics")

    def analyze_delete(self,plan,node,environment):
        from .native_classes import ClassUnsupported,shape
        if isinstance(node,ast.Name):
            member=self.local_member(plan,node)
            if member is None:return False
            from .native_properties import PropertyType
            from .native_types import alternatives
            if member.descriptor=='property'or any(isinstance(kind,PropertyType)for kind in alternatives(shape(self.field(member,node)))):
                raise ClassUnsupported(node,'deleting a property during class-body publication needs ordered class-local descriptor binding',proof='class-body property descriptor presence')
            from .native_source_display import SLOTS
            if member.name in SLOTS:
                raise ClassUnsupported(node,'deleting source display slot '+repr(member.name)+' during class publication requires restoring inherited/default slot lookup; that optional display-slot publication protocol is not implemented',proof='deleted source display slot fallback')
            if member.plan is not None:member.source_binding_deleted=True
            elif member.owner.base is not None:member.data_slot_optional=True
            self.field(member,node)
            environment.pop(member.name,None)
            environment.definite.discard(member.name)
            return True
        if not isinstance(node,ast.Attribute):return False
        receiver=self.model.expression(plan,node.value,environment)
        from .native_typed_dict import guard_attribute
        guard_attribute(self.model,node,shape(receiver))
        if getattr(shape(receiver),'_native_property',False):
            raise ClassUnsupported(node,'deleting property descriptor metadata '+repr(node.attr)+' requires its mutable metadata/update-object protocol; that property metadata deletion is not implemented',proof='mutable property object metadata')
        self.defer_member(plan,node,receiver)
        if hasattr(self.model,'properties')and self.model.properties.access(plan,node,receiver,environment,'fdel')is not None:return True
        choices=self.class_choices(shape(receiver))
        if not choices:return False
        from .native_class_slots import check_class_access
        for choice in choices:
            owner=self.owners[choice.definition]
            from .native_class_inheritance import guard_namespace_mutation
            guard_namespace_mutation(owner,node)
            if owner.node in self.local_definitions:
                raise ClassUnsupported(node,'mutating a function-local class attribute needs storage specific to each class creation',
                                       proof='independent local class namespace updates')
            name=self.model.resolved_name(plan,node)
            check_class_access(self.model,owner,name,node)
            member=self.member(owner,name)
            if member.owner is not owner:
                continue
            from .native_abc import guard_write
            guard_write(member.owner, member.name, node)
            from .native_properties import PropertyType
            from .native_types import alternatives
            property_slot=member.descriptor=='property'or any(isinstance(kind,PropertyType)for kind in alternatives(shape(self.field(member,node))))
            self.named_tuples.class_member_guard(member.owner,member.name,node,writing=True)
            from .native_dataclasses import class_member_guard as dataclass_member_guard
            dataclass_member_guard(self.model,member.owner,member.name,node)
            self.check_metadata(member,node)
            if property_slot and not self.special_name(member.name):
                member.property_slot_deleted=True
            elif member.plan is not None:
                raise ClassUnsupported(node,"deleting a class method requires updating runtime descriptor and instance lookup; that mutation protocol is not implemented",proof="mutable class method descriptor lookup")
            elif member.owner.base is not None:member.data_slot_optional=True
            self.field(member,node)
        return True

    def emit_delete(self,emitter,node):
        from .native import _string
        from .native_unions import project,union_kind
        if isinstance(node,ast.Attribute)and hasattr(self.model,'properties')and(emitter.plan.index,id(node),'fdel')in self.model.properties.accesses:
            before,owner=emitter.capture(emitter.expression(node.value))
            return before+self.model.properties.emit_access(emitter,node,owner,'fdel').code+';'
        if isinstance(node,ast.Name):
            member=self.local_member(emitter.plan,node)
            if member is None:return None
            setup=""
            def branch(kind,code):return member,"class_scope.globals",f"NameError: name '{member.name}' is not defined"
            choices=((None,None),)
        elif isinstance(node,ast.Attribute)and self.class_choices(emitter.kind(node.value)):
            setup,receiver=emitter.capture(emitter.expression(node.value))
            def branch(kind,code):
                owner=self.owners[kind.definition]
                member=self.member(owner,self.model.resolved_name(emitter.plan,node))
                message=f"AttributeError: type object '{owner.node.name}' has no attribute '{member.name}'"
                return member if member.owner is owner else None,f"({code}).module",message
        else:return None
        def remove(kind,code):
            member,module,message=branch(kind,code)
            if member is None:
                return emitter.at(f'Err::<(),String>({_string(message)}.to_owned())',node)
            index=self.model.namespace.index(member.key)
            removed=emitter.fresh()
            from .native_source_set_name import take
            removed_value = take(emitter, member, module, index)
            code=(f'{{let {removed}={removed_value};'
                  +f'if {removed}.is_some(){{{{let _released={removed};}}Ok(())}}else{{Err({_string(message)}.to_owned())}}}}')
            return emitter.at(code,node)
        if isinstance(node,ast.Name):code=remove(None,None)
        else:code=project(receiver.kind,receiver.code,remove)if union_kind(receiver.kind)else remove(receiver.kind,receiver.code)
        return setup+code+';'

    def emit_store(self,emitter,member,value,node,module="class_scope.globals"):
        from .native_classes import shape
        index=self.model.namespace.index(member.key)
        stored=dict(self.model.namespace.fields())[member.key]
        from .native_source_set_name import store
        return store(emitter, member, module, index, emitter.coerce(value, stored, node))

    def emit_assign_name(self,emitter,node,value):
        member=self.local_member(emitter.plan,node)
        if member is None:return None
        if member.name=='__slots__'and getattr(member.owner,'node',None)in getattr(self.model,'class_slots',{}):
            # The literal declaration became the instance layout; no namespace value is kept.
            return f"let _={value.code};"
        return self.emit_store(emitter,member,value,node)

    def emit_name(self,emitter,node,wanted=None):
        from .native_classes import Expression,shape
        from .native_class_globals import narrow_binding
        from .native import _string
        record=self.name_reads.get((emitter.plan.index,id(node)))
        if record is None:return None
        member,fallback=record
        wanted=wanted or emitter.kind(node)
        index=self.model.namespace.index(member.key)
        stored=dict(self.model.namespace.fields())[member.key]
        if fallback is None:
            failure=emitter.at(f'Err::<{emitter.rust_type(wanted)},String>({_string("NameError: name '"+member.name+"' is not defined")}.into())',node)
        else:
            fallback_stored=dict(self.model.namespace.fields())[fallback]
            global_index=self.model.namespace.index(fallback)
            loaded=emitter.at(f"class_global_get_{global_index}(&class_scope)",node)
            failure=narrow_binding(emitter,node,fallback_stored,wanted,loaded).code
        value=emitter.fresh()
        # The temporary borrow ends before a fallback can run another lookup.
        code=(f"{{let {value}={{class_scope.globals.borrow().value_{index}.clone()}};"
              +f"match {value}{{Some(value)=>{narrow_binding(emitter,node,stored,wanted,'value').code},None=>{failure}}}}}")
        return Expression(code,wanted)

    def emit_get(self,emitter,node,reference,member,*,instance=False,owner=None):
        from .native_classes import Expression
        from .native import _string
        stored=dict(self.model.namespace.fields())[member.key]
        from .native_immutable_class_functions import emit
        immutable=emit(self,emitter,node,reference,member,stored)
        if immutable is not None:return immutable
        owner=owner or(getattr(self,'owners',{}).get(reference.kind.definition,member.owner)if isinstance(reference.kind,ClassReferenceType)else member.owner)
        recipient=(f"'{owner.node.name}' object"if instance else
                   f"type object '{owner.node.name}'")
        message=f"AttributeError: {recipient} has no attribute '{member.name}'"
        loaded=emitter.at(f'{self.read_slot(reference,member)}.ok_or_else(||{_string(message)}.to_owned())',node)
        return Expression(loaded,stored)

    def read_slot(self,reference,member):
        """Snapshot the typed optional slot before invoking any descriptor."""
        index=self.model.namespace.index(member.key)
        from .native_class_inheritance import class_module
        actual=self.owners[reference.kind.definition]
        module=class_module(actual,member.owner,reference.code)
        return f'{{let value={module}.borrow().value_{index}.clone();value}}'

    def read_live_member(self,emitter,node,reference,member,actual,wanted,*,instance=False):
        from .native_classes import Expression, shape
        from .native import _string
        name=actual.node.name
        recipient=f"'{name}' object" if instance else f"type object '{name}'"
        message=_string(f"AttributeError: {recipient} has no attribute '{member.name}'")
        result=emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+message+'.to_owned())',node)
        for candidate in reversed(tuple(self.lookup_chain(member,node))):
            stored=shape(self.model.namespace.cells[candidate.key])
            value=emitter.coerce(Expression('value',stored),wanted,node)
            result=f'match {self.read_slot(reference,candidate)}{{Some(value)=>{value},None=>{{{result}}}}}'
        return Expression(result,wanted)

    def emit_instance_read(self,emitter,node,receiver,member,actual,written,wanted):
        """Read ``member`` through one instance of class ``actual`` (instance dictionary first)."""
        from .native_classes import Expression,shape
        reference=emitter.fresh()
        setup=f"let {reference}={{{receiver.code}.borrow().class_definition.clone()}};"
        class_reference=Expression(reference,ClassReferenceType(actual.index))
        loaded=(self.read_live_member(emitter,node,class_reference,member,actual,wanted,instance=True) if member.data_slot_optional
                else self.emit_get(emitter,node,class_reference,member,instance=True,owner=actual))
        if member.plan is not None:
            from .native_class_descriptors import emit_member
            before,function=emitter.capture(loaded)
            setup+=before
            result=emit_member(self,emitter,node,member,class_reference,function)
            if result is not None:loaded=result
        else:
            from .native_source_descriptors import emit as descriptor_get
            loaded=descriptor_get(self,emitter,node,loaded,receiver,class_reference)
        fallback=emitter.coerce(loaded,wanted,node)
        if written:
            field=actual.fields[member.name]
            index=list(actual.fields).index(member.name)
            current=emitter.fresh()
            from .native_copy_scalar_fields import load
            return (f"{{let {current}={{{load(self.model,actual,receiver.code,index)}}};"
                    f"match {current}{{Some(value)=>{emitter.coerce(Expression('value',shape(field.cell)),wanted,node)},"
                    f"None=>{{{setup}{fallback}}}}}}}")
        return "{"+setup+fallback+"}"

    def emit_attribute(self,emitter,node,receiver):
        from .native_classes import Expression
        from .native_unions import project,union_kind
        from .native_class_metadata import emit as emit_class_metadata
        metadata=emit_class_metadata(self,emitter,node,receiver)
        if metadata is not None:return metadata
        records=self.attribute_reads.get((emitter.plan.index,id(node)))
        if records is None:return None
        wanted=emitter.kind(node)
        site=(emitter.plan.index,id(node))
        instance=site in self.instance_reads
        owners=getattr(self,'read_owners',{}).get(site)
        if instance and owners and len(owners)>1:
            written=self.instance_reads[site]
            def alternative(kind,code):
                position=owners.index(self.model.classes[kind.name].index)
                return self.emit_instance_read(emitter,node,Expression(code,kind),records[position],self.owners[owners[position]],written[position],wanted)
            return Expression(project(receiver.kind,receiver.code,alternative),wanted)
        if instance:
            member=records[0]
            actual=self.owners[owners[0]]if owners else member.owner
            return Expression(self.emit_instance_read(emitter,node,receiver,member,actual,self.instance_reads[site],wanted),wanted)
        def branch(kind,code):
            member=records[owners.index(kind.definition)]if owners else next(member for member in records if member.owner.index==kind.definition)
            if member.dynamic_slot:
                reference=Expression('('+code+')',kind)
                actual=self.owners[kind.definition]
                return self.read_live_member(emitter,node,reference,member,actual,wanted).code
            from .native_immediate_classmethod import direct_payload
            direct=direct_payload(emitter,node,Expression(code,kind),member)
            if direct is not None:return direct.code
            reference=Expression(f"({code}).clone()",kind)
            loaded=self.emit_get(emitter,node,reference,member)
            if member.descriptor=='property':
                from .native_class_globals import narrow_binding
                return narrow_binding(emitter,node,loaded.kind,wanted,loaded.code).code
            if member.plan is not None:
                from .native_class_descriptors import emit_member
                before,function=emitter.capture(loaded)
                result=emit_member(self,emitter,node,member,reference,function)
                if result is not None:loaded=Expression("{"+before+result.code+"}",result.kind)
            else:
                from .native_source_descriptors import emit as descriptor_get
                loaded=descriptor_get(self,emitter,node,loaded,Expression('()','none'),reference)
            return emitter.coerce(loaded,wanted,node)
        code=project(receiver.kind,receiver.code,branch)if union_kind(receiver.kind)else branch(receiver.kind,receiver.code)
        return Expression(code,wanted)

    def emit_definition(self,emitter,node):
        if emitter.plan.class_body is None or not isinstance(node,ast.FunctionDef):return ""
        from .native_classes import Expression,shape
        member=self.member(emitter.plan.class_body,self.model.resolved_name(emitter.plan,node))
        update=self.property_accessors.get(node)
        if update is not None:
            from .native_property_decorators import emit_replacement
            return self.emit_store(emitter,member,emit_replacement(emitter,node,update),node)
        if member.descriptor=='property':
            from .native_properties import registry as properties
            value=Expression(self.model.callable_cells.reference_code(emitter,member.plan),shape(member.function_cell))
            descriptor=properties(self.model).emit_construct(emitter,node,[value,Expression('()','none'),Expression('()','none'),Expression('()','none')],('decorator_property',))
            return self.emit_store(emitter,member,descriptor,node)
        if not member.observed:
            from .native_source_set_name import note_definition
            return note_definition(emitter, member)
        value=Expression(self.model.callable_cells.reference_code(emitter,member.plan),shape(member.function_cell))
        return self.emit_store(emitter,member,value,node)

    def qualname(self,owner):
        parent=self.parents.get(owner.index)
        if parent is not None:return self.qualname(parent)+"."+owner.node.name
        if owner.node not in self.local_definitions:return owner.node.name
        names=[owner.node.name]
        current=self.unit.parents.get(id(owner.node))
        while current is not None:
            if isinstance(current,(ast.FunctionDef,ast.AsyncFunctionDef)):
                names.extend(('<locals>',current.name))
            elif isinstance(current,ast.ClassDef):
                names.append(current.name)
            current=self.unit.parents.get(id(current))
        return '.'.join(reversed(names))


def requires_namespaces(program):
    from .native_annotations import executable_nodes
    from .native_module_linking import native_adapter_module_names
    native_adapters=native_adapter_module_names(program)
    for unit in program.units:
        if unit.name in native_adapters:continue
        from .native_source_class_cells import requires_namespace
        if requires_namespace(unit):return True
        classes=[node for node in executable_nodes(unit.tree)if isinstance(node,ast.ClassDef)]
        names={node.name for node in classes}
        if classes:
            # Exposing __func__ requires the class slot captured with the method.
            if any(isinstance(node,ast.Attribute) and node.attr=='__func__'
                   for node in executable_nodes(unit.tree)):return True
            from .native_literal_keyword_calls import applies
            if any(isinstance(node,ast.Call) and applies(node)
                   and (isinstance(node.func, ast.Attribute) or isinstance(node.func, ast.Name) and node.func.id in names)
                   for node in executable_nodes(unit.tree)):
                return True
        parents={id(child):parent for parent in executable_nodes(unit.tree)for child in ast.iter_child_nodes(parent)}
        for owner in classes:
            if unit.scopes[unit.scope_for(owner).parent].kind=='function':return True
            from .native_class_operators import SUPPORTED_SLOTS
            from .native_source_attribute_hooks import SLOTS as ATTRIBUTE_HOOKS
            if any(isinstance(member,ast.FunctionDef)and member.name in SUPPORTED_SLOTS|ATTRIBUTE_HOOKS|{'__new__','__call__','__copy__','__bytes__','__next__','__int__','__float__','__complex__','__abs__','__round__','__ceil__','__floor__','__trunc__','__get__','__set_name__'}for member in owner.body):return True
            if owner.bases or owner.keywords or owner.decorator_list:return True
            if any(isinstance(node,(ast.ClassDef,ast.Assign,ast.AugAssign,ast.Delete,ast.If,ast.Import,ast.ImportFrom))or isinstance(node,ast.AnnAssign)and node.value is not None or isinstance(node,ast.FunctionDef)and node.decorator_list for node in owner.body):return True
        if classes and any(isinstance(node,ast.Call)and isinstance(node.func,ast.Name)and node.func.id=='print'
                           and any(keyword.arg=='file'and not isinstance(keyword.value,(ast.Attribute,ast.Constant))for keyword in node.keywords)
                           for node in executable_nodes(unit.tree)):
            # print(file=writer) may dispatch to a source write/flush method.
            return True
        method_names={member.name for owner in classes for member in owner.body
                      if isinstance(member,ast.FunctionDef)and not member.decorator_list
                      and not ClassNamespaces.special_name(member.name)}
        for node in executable_nodes(unit.tree):
            if isinstance(node,ast.Attribute)and isinstance(node.ctx,ast.Store)and node.attr in method_names:return True
            if not isinstance(node,ast.Name)or not isinstance(node.ctx,ast.Load)or node.id not in names:continue
            parent=parents.get(id(node))
            if not(isinstance(parent,ast.Call)and parent.func is node):return True
            if any(isinstance(argument,ast.Starred)for argument in parent.args):return True
    return False
