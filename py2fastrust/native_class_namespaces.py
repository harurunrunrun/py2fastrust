"""Typed class namespaces keyed by official definition and binding owners.

Class references capture the defining module. A module initialization executes
each admitted class definition once, so separate typed slots can represent its
namespace without a heterogeneous dictionary or a bytecode interpreter.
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
        self.members={}
        self.name_reads={}
        self.attribute_reads={}
        self.instance_reads={}
        self.own_names={}
        self.read_owners={}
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
        result=self.members.get((owner.index,name))
        if result is None and getattr(owner,'base',None)is not None:
            from .native_class_inheritance import defined_in_chain
            if defined_in_chain(self,owner,name):result=self.member(owner,name)
        return result

    def field(self,member,node):
        namespace=self.model.namespace
        namespace.incoming.setdefault(member.key,{})
        namespace.active.add(member.key)
        return namespace.refresh(member.key,node)

    def contribute(self,member,value,node,role="store"):
        self.model.namespace.incoming.setdefault(member.key,{})[(role,self.unit.ordinal(node))]=value
        return self.field(member,node)

    def register(self,owner,parent=None):
        self.owners[owner.index]=owner
        self.scopes[self.unit.scope_for(owner.node).ordinal]=owner
        self.keys[id(owner.node)]=self.model.class_key(owner)
        scope=self.unit.scope_for(owner.node).ordinal
        own=self.__dict__.setdefault('own_names',{})[owner.index]={binding.name for binding in self.unit.bindings
                                          if binding.owner==scope and binding.role in {'definition','store','delete'}}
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

    def register_child(self,owner,node,child):
        from .native_classes import Cell
        member=self.member(owner,self.model.resolved_name(self.model.module,node))
        self.contribute(member,Cell(ClassReferenceType(child.index)),node,"class_definition")

    def receiver_kind(self,owner,node):
        from .native_class_descriptors import receiver_kind
        return receiver_kind(self,owner,node)

    def register_method(self,owner,name,plan):
        from .native_classes import Cell
        member=self.member(owner,name)
        member.plan=plan
        member.function_cell=Cell("function",(self.unit.ordinal(plan.node),))
        return member

    @staticmethod
    def class_statement(node):
        return isinstance(node,(ast.Assign,ast.AnnAssign,ast.AugAssign,ast.Delete,ast.Expr))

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
        if self.special_name(member.name)and not bind_alias(self,plan,node,value):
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
        from .native_class_descriptors import prepare_definition
        member=self.member(plan.class_body,self.model.resolved_name(plan,node))
        prepare_definition(self,plan,node,member,environment)

    def emit_prepare_definition(self,emitter,node):
        if isinstance(node,ast.ClassDef):
            from .native_class_inheritance import emit_base
            from .native_dataclasses import emit_prepare_definition as emit_dataclass
            return (emit_base(emitter,node)or self.named_tuples.emit_prepare_definition(emitter,node))+emit_dataclass(emitter,node)
        if emitter.plan.class_body is None or not isinstance(node,ast.FunctionDef):return ""
        from .native_class_descriptors import emit_prepare_definition
        member=self.member(emitter.plan.class_body,self.model.resolved_name(emitter.plan,node))
        return emit_prepare_definition(self,emitter,node,member)

    def descriptor_receiver(self,kind,name):
        from .native_classes import InstanceType
        if isinstance(kind,InstanceType):owners=(self.model.classes[kind.name],)
        else:owners=tuple(self.owners[choice.definition]for choice in self.class_choices(kind))
        return any((owner.index,name)in self.members and(self.members[(owner.index,name)].plan is not None and self.members[(owner.index,name)].descriptor!="function"
                    or getattr(self.members[(owner.index,name)],'function_slot_writes',False)
                    or name in owner.fields and owner.fields[name].written)for owner in owners)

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
            else:value=self.field(member,node)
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
        union=analyze_union_instance_attribute(self,plan,node,receiver_kind)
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
            from .native_dataclasses import class_member_guard as dataclass_member_guard
            dataclass_member_guard(self.model,member.owner,member.name,node)
            if getattr(member,'source_binding_deleted',False):
                from .native_classes import ClassUnsupported
                raise ClassUnsupported(node,'class function attribute '+repr(member.name)+' is deleted during class publication; reading that removed function slot through its class reference is not implemented',proof='deleted class function attribute lookup')
            self.check_metadata(member,node)
            if member.plan is not None:
                self.observe_method(member,node)
                from .native_class_descriptors import analyze_member
                value=analyze_member(self,plan,node,member,receiver,environment,actual=self.owners[choice.definition])
                if value is None:value=self.field(member,node)
            else:value=self.field(member,node)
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
            check_class_access(self.model,self.owners[choice.definition],self.model.resolved_name(plan,node),node)
            member=self.member(self.owners[choice.definition],self.model.resolved_name(plan,node))
            from .native_class_inheritance import own_write_guard
            own_write_guard(member,choice.definition,node)
            from .native_properties import PropertyType
            from .native_types import alternatives
            if any(isinstance(kind,PropertyType)for kind in alternatives(shape(self.field(member,node))))or any(isinstance(kind,PropertyType)for kind in alternatives(shape(value))):
                raise ClassUnsupported(node,'replacing a property through a class reference requires mutable descriptor-slot publication and instance lookup invalidation; that property replacement protocol is not implemented',proof='mutable property class-slot lookup')
            self.named_tuples.class_member_guard(member.owner,member.name,node,writing=True)
            from .native_dataclasses import class_member_guard as dataclass_member_guard
            dataclass_member_guard(self.model,member.owner,member.name,node)
            self.check_metadata(member,node)
            if member.plan is not None:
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
                raise ClassUnsupported(node,'deleting a property class slot requires invalidating its data-descriptor and instance-dictionary lookup; mutable property presence is not implemented',proof='mutable property descriptor presence')
            from .native_source_display import SLOTS
            if member.name in SLOTS:
                raise ClassUnsupported(node,'deleting source display slot '+repr(member.name)+' during class publication requires restoring inherited/default slot lookup; that optional display-slot publication protocol is not implemented',proof='deleted source display slot fallback')
            if member.plan is not None:member.source_binding_deleted=True
            self.field(member,node)
            environment.pop(member.name,None)
            environment.definite.discard(member.name)
            return True
        if not isinstance(node,ast.Attribute):return False
        receiver=self.model.expression(plan,node.value,environment)
        if getattr(shape(receiver),'_native_property',False):
            raise ClassUnsupported(node,'deleting property descriptor metadata '+repr(node.attr)+' requires its mutable metadata/update-object protocol; that property metadata deletion is not implemented',proof='mutable property object metadata')
        self.defer_member(plan,node,receiver)
        if hasattr(self.model,'properties')and self.model.properties.access(plan,node,receiver,environment,'fdel')is not None:return True
        choices=self.class_choices(shape(receiver))
        if not choices:return False
        from .native_class_slots import check_class_access
        for choice in choices:
            check_class_access(self.model,self.owners[choice.definition],self.model.resolved_name(plan,node),node)
            member=self.member(self.owners[choice.definition],self.model.resolved_name(plan,node))
            from .native_class_inheritance import own_write_guard
            own_write_guard(member,choice.definition,node)
            from .native_properties import PropertyType
            from .native_types import alternatives
            if member.descriptor=='property'or any(isinstance(kind,PropertyType)for kind in alternatives(shape(self.field(member,node)))):
                raise ClassUnsupported(node,'deleting a property class slot requires invalidating its data-descriptor and instance-dictionary lookup; mutable property presence is not implemented',proof='mutable property descriptor presence')
            self.named_tuples.class_member_guard(member.owner,member.name,node,writing=True)
            from .native_dataclasses import class_member_guard as dataclass_member_guard
            dataclass_member_guard(self.model,member.owner,member.name,node)
            self.check_metadata(member,node)
            if member.plan is not None:
                raise ClassUnsupported(node,"deleting a class method requires updating runtime descriptor and instance lookup; that mutation protocol is not implemented",proof="mutable class method descriptor lookup")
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
                member=self.member(self.owners[kind.definition],self.model.resolved_name(emitter.plan,node))
                return member,f"({code}).module",f"AttributeError: type object '{member.owner.node.name}' has no attribute '{member.name}'"
        else:return None
        def remove(kind,code):
            member,module,message=branch(kind,code)
            index=self.model.namespace.index(member.key)
            removed=emitter.fresh()
            code=(f'{{let {removed}={{{module}.borrow_mut().value_{index}.take()}};'
                  +f'if {removed}.is_some(){{{{let _released={removed};}}Ok(())}}else{{Err({_string(message)}.to_owned())}}}}')
            return emitter.at(code,node)
        if isinstance(node,ast.Name):code=remove(None,None)
        else:code=project(receiver.kind,receiver.code,remove)if union_kind(receiver.kind)else remove(receiver.kind,receiver.code)
        return setup+code+';'

    def emit_store(self,emitter,member,value,node,module="class_scope.globals"):
        from .native_classes import shape
        index=self.model.namespace.index(member.key)
        stored=dict(self.model.namespace.fields())[member.key]
        return f"{module}.borrow_mut().value_{index}=Some({emitter.coerce(value,stored,node)});"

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
        index=self.model.namespace.index(member.key)
        stored=dict(self.model.namespace.fields())[member.key]
        from .native_immutable_class_functions import emit
        immutable=emit(self,emitter,node,reference,member,stored)
        if immutable is not None:return immutable
        owner=owner or(getattr(self,'owners',{}).get(reference.kind.definition,member.owner)if isinstance(reference.kind,ClassReferenceType)else member.owner)
        recipient=(f"'{owner.node.name}' object"if instance else
                   f"type object '{owner.node.name}'")
        message=f"AttributeError: {recipient} has no attribute '{member.name}'"
        loaded=emitter.at(f'{{let value={reference.code}.module.borrow().value_{index}.clone();value.ok_or_else(||{_string(message)}.to_owned())}}',node)
        return Expression(loaded,stored)

    def emit_instance_read(self,emitter,node,receiver,member,actual,written,wanted):
        """Read ``member`` through one instance of class ``actual`` (instance dictionary first)."""
        from .native_classes import Expression,shape
        reference=emitter.fresh()
        setup=f"let {reference}={{{receiver.code}.borrow().class_definition.clone()}};"
        class_reference=Expression(reference,ClassReferenceType(actual.index))
        loaded=self.emit_get(emitter,node,class_reference,member,instance=True,owner=actual)
        if member.plan is not None:
            from .native_class_descriptors import emit_member
            before,function=emitter.capture(loaded)
            setup+=before
            result=emit_member(self,emitter,node,member,class_reference,function)
            if result is not None:loaded=result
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
            from .native_immediate_classmethod import direct_payload
            direct=direct_payload(emitter,node,Expression(code,kind),member)
            if direct is not None:return direct.code
            reference=Expression(f"({code}).clone()",kind)
            loaded=self.emit_get(emitter,node,reference,member)
            if member.plan is not None:
                from .native_class_descriptors import emit_member
                before,function=emitter.capture(loaded)
                result=emit_member(self,emitter,node,member,reference,function)
                if result is not None:loaded=Expression("{"+before+result.code+"}",result.kind)
            return emitter.coerce(loaded,wanted,node)
        code=project(receiver.kind,receiver.code,branch)if union_kind(receiver.kind)else branch(receiver.kind,receiver.code)
        return Expression(code,wanted)

    def emit_definition(self,emitter,node):
        if emitter.plan.class_body is None or not isinstance(node,ast.FunctionDef):return ""
        from .native_classes import Expression,shape
        member=self.member(emitter.plan.class_body,self.model.resolved_name(emitter.plan,node))
        if member.descriptor=='property':
            from .native_properties import registry as properties
            value=Expression(self.model.callable_cells.reference_code(emitter,member.plan),shape(member.function_cell))
            descriptor=properties(self.model).emit_construct(emitter,node,[value,Expression('()','none'),Expression('()','none'),Expression('()','none')],('decorator_property',))
            return self.emit_store(emitter,member,descriptor,node)
        if not member.observed:return ""
        value=Expression(self.model.callable_cells.reference_code(emitter,member.plan),shape(member.function_cell))
        return self.emit_store(emitter,member,value,node)

    def qualname(self,owner):
        parent=self.parents.get(owner.index)
        return (self.qualname(parent)+"."if parent is not None else"")+owner.node.name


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
        parents={id(child):parent for parent in executable_nodes(unit.tree)for child in ast.iter_child_nodes(parent)}
        for owner in classes:
            from .native_class_operators import SUPPORTED_SLOTS
            if any(isinstance(member,ast.FunctionDef)and member.name in SUPPORTED_SLOTS|{'__call__','__copy__','__bytes__','__next__','__int__','__float__','__complex__','__abs__','__round__','__ceil__','__floor__','__trunc__'}for member in owner.body):return True
            if owner.bases or owner.keywords or owner.decorator_list:return True
            if any(isinstance(node,(ast.ClassDef,ast.Assign,ast.AugAssign,ast.Delete))or isinstance(node,ast.AnnAssign)and node.value is not None or isinstance(node,ast.FunctionDef)and node.decorator_list for node in owner.body):return True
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
    return False
