"""Typed native frame emission for linked, independently scoped Python modules."""
import ast

from .native_module_linking import LinkedProgram,ModuleLinker,ModuleType,ClassReferenceType,UNIMPLEMENTED_IMPORT_METADATA,ANNOTATION_METADATA

# Imported lazily by the public API's linked path. These backend subclasses
# operate on original AST nodes; they never wrap user classes in fake ASTs.
from .native_classes import Model,Emitter,Cell,FunctionPlan,ClassUnsupported,Expression,shape,merge
from .native_class_globals import Namespace
from .native_aot_callables import CallableCells
from .native_linked_builtins import LinkedBuiltinBindings


class LinkedNamespace(Namespace):
    def fallback_runtime(self,emitter,name,kind):
        return self.model.callable_cells.linked_builtins.fallback_runtime(emitter,name,kind)

    def eligible(self,name):return name.startswith('\0module:')or super().eligible(name)


class LinkedCallableCells(CallableCells):
    def __init__(self,model):
        super().__init__(model)
        self.canonical_builtin_cells={}
        self.linked_builtins=LinkedBuiltinBindings(self)
        self.function_bindings.update(model.functions)
        self.used.update(self.definition(plan)for plan in model.functions.definitions.values())
        for name,plan in model.functions.items():
            model.namespace.active.add(name)
            model.namespace.refresh(name,plan.node)

    def stable_direct(self,plan,node,environment=None):return False

    def value(self,plan,node,environment):
        from .native_class_body_function_reads import read as published_function
        value=published_function(self,plan,node)
        if value is not None:return value
        from .native_function_body_binding_reads import read as initialized_module_read
        value=initialized_module_read(self,plan,node)
        if value is not None:return value
        value=self.linked_builtins.value(plan,node,environment)
        return super().value(plan,node,environment)if value is None else value

    def read_emission(self,emitter,node):
        value=self.linked_builtins.read_emission(emitter,node)
        return super().read_emission(emitter,node)if value is None else value

    def candidate(self,plan,node,environment):
        if self.linked_builtins.candidate(plan,node,environment):return True
        if isinstance(node.func,ast.Attribute):
            receiver=self.model.module_linker.pure_cell(plan,node.func.value,environment)
            if receiver is not None and self.model.class_namespaces.descriptor_receiver(shape(receiver),self.model.resolved_name(plan,node.func)):return True
        value=self.model.module_linker.pure_cell(plan,node.func,environment)
        if value is not None and isinstance(value.root().tag,ClassReferenceType):return False
        if value is not None and isinstance(node.func,ast.Attribute):
            if getattr(shape(value),"_native_function_reference",False):return True
            from .native_type_objects import BuiltinClass
            from .native_types import alternatives
            if any(isinstance(kind,BuiltinClass)for kind in alternatives(shape(value))):return True
        if isinstance(node.func,ast.Attribute):
            receiver=self.receivers.get((plan.index,id(node)))
            if receiver is None:receiver=self.model.module_linker.pure_cell(plan,node.func.value,environment)
            if receiver is not None and self.model.module_linker.module_receiver_kinds(shape(receiver),node.func.attr):return True
        return super().candidate(plan,node,environment)

    def reference_code(self,emitter,plan):
        from .native_callable_carriers import construct
        from .native_function_instances import emit_module_instance,module_instanced
        context=self.model.module_linker.capture_context(emitter)
        if module_instanced(self.model,plan.node):
            return construct(self,self.definition(plan),emit_module_instance(emitter,plan),context)
        return construct(self,self.definition(plan),context)

    def lambda_reference_code(self,emitter,plan,instance):
        from .native_callable_carriers import construct
        return construct(self,self.definition(plan),instance,self.model.module_linker.capture_context(emitter))

    def call_pattern(self,definition,kind=None):return super().call_pattern(definition,kind)

    def reference_pattern(self,definition,kind=None):return super().reference_pattern(definition,kind)

    def lexical_reference_code(self,emitter,plan,owner):
        from .native_function_instances import instanced,reference
        from .native_callable_carriers import construct
        environment=reference(self.model.lexical,emitter,plan,owner)if instanced(self.model.lexical,plan)else'('+owner+').clone()'
        return construct(self,self.definition(plan),environment,self.model.module_linker.capture_context(emitter))

    def call_context_setup(self,emitter,target):
        from .native_call_context_effects import incoming_module
        plan=self.plans[target]if isinstance(target,int)else target
        if not incoming_module(self.model,plan):return ""
        return self.model.module_linker.call_context(emitter,"class_defining_module")

    def call_payload_layout(self,definition):
        from .native_global_callable_payload import linked_layout
        return linked_layout(self,definition)

    def runtime(self):
        from .native_callable_carriers import runtime
        return runtime(self.model)

class LinkedModel(Model):
    def __init__(self,linked,filename,integer,string_mode):
        self.module_linker=ModuleLinker(linked)
        self.module_linker.model=self
        self.module_plans={}
        super().__init__(linked.unit.tree,filename,integer,linked.unit.native_imports,unit=linked.unit,string_mode=string_mode)

    def create_namespace(self):
        from .native_class_namespaces import ClassNamespaces
        self.class_namespaces=ClassNamespaces(self)
        return LinkedNamespace(self)

    def create_callable_cells(self):
        provider=LinkedCallableCells(self)
        from .native_linked_members import MathAdapter,SysAdapter
        provider.register_member_adapter('math',MathAdapter)
        provider.register_member_adapter('sys',SysAdapter)
        from .native_mapping_proxy import TypesAdapter
        provider.register_member_adapter('types',TypesAdapter)
        from .native_stdlib_string import StringAdapter
        provider.register_member_adapter('string',StringAdapter)
        from .native_atexit import AtexitAdapter
        provider.register_member_adapter('atexit',AtexitAdapter)
        from .native_statistics import StatisticsAdapter
        provider.register_member_adapter('statistics',StatisticsAdapter)
        from .native_decimal import DecimalAdapter
        provider.register_member_adapter('decimal',DecimalAdapter)
        from .native_int_enum import EnumAdapter
        provider.register_member_adapter('enum',EnumAdapter)
        from .native_struct import StructAdapter
        provider.register_member_adapter('struct',StructAdapter)
        from .native_random import RandomAdapter
        provider.register_member_adapter('random',RandomAdapter)
        from .native_graphlib import GraphlibAdapter
        provider.register_member_adapter('graphlib',GraphlibAdapter)
        from .native_fnmatch import FnmatchAdapter
        provider.register_member_adapter('fnmatch',FnmatchAdapter)
        from .native_contextlib import ContextlibAdapter
        provider.register_member_adapter('contextlib',ContextlibAdapter)
        from .native_abc import AbcAdapter
        provider.register_member_adapter('abc',AbcAdapter)
        from .native_fractions import FractionsAdapter
        provider.register_member_adapter('fractions',FractionsAdapter)
        from .native_arrays import ArrayAdapter
        provider.register_member_adapter('array',ArrayAdapter)
        from .native_typing_aliases import TypingAdapter
        provider.register_member_adapter('typing',TypingAdapter)
        from .native_itertools import ItertoolsAdapter
        provider.register_member_adapter('itertools',ItertoolsAdapter)
        from .native_functools_reduce import FunctoolsAdapter
        provider.register_member_adapter('functools',FunctoolsAdapter)
        from .native_operator_binary import OperatorAdapter
        provider.register_member_adapter('operator',OperatorAdapter)
        from .native_frame_heapq import HeapAdapter
        provider.register_member_adapter('heapq',HeapAdapter)
        from .native_frame_bisect import BisectAdapter
        provider.register_member_adapter('bisect',BisectAdapter)
        from .native_copy_module import CopyAdapter
        provider.register_member_adapter('copy',CopyAdapter)
        from .native_dataclasses import DataclassesAdapter
        provider.register_member_adapter('dataclasses',DataclassesAdapter)
        from .native_time_module import TimeAdapter
        provider.register_member_adapter('time',TimeAdapter)
        from .native_cmath_module import CmathAdapter
        provider.register_member_adapter('cmath',CmathAdapter)
        from .native_regex import RegexAdapter
        provider.register_member_adapter('re',RegexAdapter)
        from .native_os_module import OsAdapter
        provider.register_member_adapter('os',OsAdapter)
        from .native_class_counters import CollectionsAdapter
        provider.register_member_adapter('collections',CollectionsAdapter)
        return provider

    def builtin_identity(self,plan,node,environment):
        identity=super().builtin_identity(plan,node,environment)
        provider=getattr(self,'callable_cells',None)
        return identity if provider is None else provider.linked_builtins.identity(plan,node,identity)

    def emitter(self,plan):return LinkedEmitter(self,plan)

    def class_runtime_context(self,owner):
        return "class_definition:ClassClassRef","class_definition:ClassClassRef","class_definition:class_definition.clone()"

    def finish_runtime(self,source):return render_linked_runtime(self,source)

    def is_module_plan(self,plan):return plan in self.module_plans.values()or plan is self.module

    def exec_plan(self,node):
        """The module-body plan an exec(<literal>) call runs, if node is one."""
        if not isinstance(node,ast.Call)or not self.unit.exec_units:return None
        try:ordinal=self.unit.main.ordinal(node)
        except KeyError:return None
        name=self.unit.exec_units.get(ordinal)
        if name is None or self.unit.original_unit(node)is not self.unit.main:return None
        return getattr(self,'exec_plans',{}).get(name)

    def iter_nodes(self):
        from .native_annotations import executable_nodes
        for unit in self.unit.executable_source_units:
            for node in executable_nodes(unit.tree):
                if id(node)in self.unit.node_ordinals:yield node


    def iter_bindings(self):return self.unit.iter_bindings(executable_only=True)

    def call_global_names(self,caller,callee,environment):
        return {binding.name for binding in self.unit.bindings
                if self.module_owner(binding.owner)and self.unit.unit_for_scope(binding.owner).name==callee.module_name
                and binding.role not in {"load","parameter"}}

    def discover(self):
        linker=self.module_linker
        self.exec_plans={}
        self.conditional_module_functions = set()
        self.repeated_module_definitions = set()
        for unit in self.unit.executable_source_units:
            if unit is self.unit.main:plan=self.module
            else:
                plan=FunctionPlan(unit.tree,len(self.plans),visible_definitions=set(),global_names=set())
                self.bind_plan_origin(plan,unit.tree)
                merge(plan.result,Cell("none"),unit.tree)
                self.plans.append(plan)
            self.module_plans[unit.name]=plan
            if unit.name in self.unit.exec_units.values():
                self.exec_plans[unit.name]=plan
                continue
            linker.modules[unit.name].initializer=plan
        from .native_class_inheritance import imported_base,inherit_multiple,static_base,static_bases
        from .native_user_exceptions import discover as discover_exception
        from .native_int_enum import discover as discover_enum
        from .native_abc import root as abc_root
        pending,discovered=set(),set()

        def discover_class(unit,node):
            key=self.definition_name(node)
            if node in discovered:return self.classes.get(key)
            if node in pending:
                raise ClassUnsupported(node,'this imported class hierarchy is cyclic; dynamic generation-dependent class bases are not implemented',
                                       proof='acyclic source-class inheritance')
            if discover_exception(self,unit,node) or discover_enum(self,unit,node):
                discovered.add(node)
                return None
            if key in self.classes or key in self.functions:raise ClassUnsupported(node)
            pending.add(node)
            secondary=()
            order=()
            if len(node.bases)>1:
                (base,*secondary),order=static_bases(self,unit,node,discover_class)
                self.multiple_class_bases=True
            else:
                base=static_base(self,unit,node,discover_class)
            if base is None:
                imported=imported_base(self,unit,node)
                if imported is not None:
                    base=discover_class(*imported)
                    if base is None or base.node.bases and base.base is None and not(base.abc_root or base.typed_dict):
                        raise ClassUnsupported(node.bases[0],'this imported base uses a class factory or exception hierarchy that cannot supply an ordinary source instance layout',
                                               proof='ordinary source-class inheritance')
                    if base.module_name != unit.name:self.class_ancestry_required=True
            from .native_typed_dict import root as typed_dict_root
            owner=self.discover_class(node,key,base=base,abc_root=abc_root(self,unit,node),
                                      typed_dict_root=typed_dict_root(self,unit,node),secondary_bases=tuple(secondary),
                                      source_mro=order or inherit_multiple(self,node,base))
            self.namespace.incoming.setdefault(key,{})[("class_definition",self.unit.ordinal(node))]=Cell(ClassReferenceType(owner.index))
            self.namespace.active.add(key)
            pending.remove(node)
            discovered.add(node)
            return owner

        for unit in self.unit.executable_source_units:
            for node in unit.tree.body:
                if isinstance(node,ast.ClassDef):
                    discover_class(unit,node)
                elif isinstance(node,ast.FunctionDef):
                    key=self.definition_name(node)
                    if key in self.classes:raise ClassUnsupported(node)
                    self.register_function(node,key)
                elif isinstance(node, ast.Try):
                    self.discover_protected_functions(node)
                else:
                    self.discover_loop_functions(node)
        self.class_namespaces.discover_local_definitions()
        from .native_source_class_cells import validate as validate_class_cells
        validate_class_cells(self)
        linker.seed_namespaces()

    def discover_protected_functions(self, node):
        """Register module-owned definitions in the original branches of a protected region."""
        branches = [node.body, node.orelse, node.finalbody, *(handler.body for handler in node.handlers)]
        for branch in branches:
            for statement in branch:
                if isinstance(statement, ast.FunctionDef):
                    key = self.definition_name(statement)
                    if key in self.classes:raise ClassUnsupported(statement)
                    self.register_function(statement, key)
                    self.conditional_module_functions.add(key)
                elif isinstance(statement, ast.Try):
                    self.discover_protected_functions(statement)
                else:
                    self.discover_loop_functions(statement)

    def discover_loop_functions(self,node):
        from .native_function_instances import module_loop_definitions
        for function in module_loop_definitions(node):
            if function.decorator_list:
                raise ClassUnsupported(function.decorator_list[0],'decorating a repeatedly published module function needs a per-execution decorator binding',
                                       proof='repeated module function decoration')
            key=self.definition_name(function)
            if key in self.classes:raise ClassUnsupported(function)
            self.repeated_module_definitions.add(self.unit.ordinal(function))
            self.conditional_module_functions.add(key)
            self.register_function(function,key)

    def expression(self,plan,node,environment):
        if isinstance(node,ast.Attribute):
            from .native_class_inheritance import analyze_super_read
            inherited=analyze_super_read(self,plan,node,environment)
            if inherited is not None:return inherited
        plan_of_exec=self.exec_plan(node)
        if plan_of_exec is not None:
            # exec(<literal>) runs its code object in these module globals.
            self.activate_frame(plan,node,plan_of_exec,environment)
            return self.remember(plan,node,Cell("none"))
        from .native_typing_metadata import registry
        metadata=registry(self).analyze(plan,node,environment)
        if metadata is not None:return metadata
        if isinstance(node,ast.Name):
            from .native_source_class_cells import analyze as analyze_class_cell
            value=analyze_class_cell(self,plan,node)
            if value is not None:return value
            value=self.class_namespaces.read_name(plan,node,environment)
            if value is not None:return value
        if isinstance(node,ast.Name)and node.id in ANNOTATION_METADATA:
            binding=self.unit.binding_for(node)
            if (binding is not None and self.module_owner(binding.owner)
                    and binding.name not in self.global_written_names
                    and binding.name not in self.namespace.incoming):
                raise ClassUnsupported(node,'this implicit lazy module annotation binding needs its deferred annotation object and defining-namespace evaluation protocol; explicit ordinary user bindings with this name remain supported',proof='implicit module annotation namespace')
        if isinstance(node,ast.Name)and node.id in UNIMPLEMENTED_IMPORT_METADATA-{'__spec__'}:
            binding=self.unit.binding_for(node)
            if binding is not None and self.module_owner(binding.owner):
                raise ClassUnsupported(node,f"module metadata binding {node.id!r} needs its Python import-spec/namespace object representation; that protocol is not implemented on the linked native path")
        return super().expression(plan,node,environment)

    def attribute_value(self,plan,node,receiver,environment):
        from .native_function_defaults import analyze_read
        default=analyze_read(self,plan,node,receiver)
        if default is not None:return default
        from .native_typed_dict import guard_attribute
        guard_attribute(self,node,shape(receiver))
        from .native_source_attribute_hooks import analyze as analyze_attribute_hook
        hooked=analyze_attribute_hook(self,plan,node,receiver,environment)
        if hooked is not None:return hooked
        self.class_namespaces.defer_member(plan,node,receiver)
        from .native_classes import InstanceType
        from .native_types import alternatives
        from .native_vendored_guards import check_attribute
        for kind in alternatives(shape(receiver)):
            if isinstance(kind,InstanceType):check_attribute(self,plan,node,self.classes[kind.name],self.resolved_name(plan,node))
        from .native_function_metadata import analyze as function_metadata
        metadata=function_metadata(self,plan,node,shape(receiver))
        if metadata is not None:return metadata
        from .native_classes import InstanceType
        if isinstance(shape(receiver),InstanceType)and node.attr=='__dict__':
            raise ClassUnsupported(node,'instance __dict__ mapping access and overrides are not implemented; property data descriptors cannot be replaced by a fabricated instance dictionary',proof='real instance dictionary and data-descriptor precedence')
        if hasattr(self,'properties'):
            value=self.properties.access(plan,node,receiver,environment)
            if value is not None:return value
        from .native_cached_property import analyze as cached_property
        value=cached_property(self,plan,node,receiver,environment)
        if value is not None:return value
        from .native_source_function_descriptors import analyze as function_descriptor
        value=function_descriptor(self.class_namespaces,plan,node,receiver,environment)
        if value is not None:return value
        if receiver.root().tag=='object':
            owner=self.classes[receiver.root().args[0]]
            member=self.class_namespaces.lookup(owner,self.resolved_name(plan,node))
            if member is not None and member.plan is not None and member.descriptor!="function":
                value=self.class_namespaces.analyze_attribute(plan,node,receiver,environment)
                if value is not None:return value
        return super().attribute_value(plan,node,receiver,environment)

    def attribute_item(self,plan,node,receiver,environment):
        result=self.class_namespaces.analyze_attribute(plan,node,receiver,environment)
        if result is not None:return result
        if not self.module_linker.module_receiver_kinds(shape(receiver),node.attr):return None
        self.module_linker.attribute_receivers[(plan.index,id(node))]=self.cell_for_kind(shape(receiver))
        result=self.cell(plan,node)
        for kind in self.module_linker.module_choices(receiver):
            value=self.module_linker.export_cell(kind,node.attr,node,context=(plan,environment))
            self.namespace.contribute(result,value,node,force=True)
        return self.remember(plan,node,result)

    def attribute_target(self,plan,node,receiver,value,environment):
        from .native_function_defaults import analyze_write
        if analyze_write(self,plan,node,receiver,value):return True
        from .native_typed_dict import guard_attribute
        guard_attribute(self,node,shape(receiver))
        if getattr(shape(receiver),'_native_property',False):
            raise ClassUnsupported(node,'assigning property descriptor metadata '+repr(node.attr)+' requires its mutable metadata/update-object protocol; that property metadata mutation is not implemented',proof='mutable property object metadata')
        self.class_namespaces.defer_member(plan,node,receiver)
        from .native_classes import InstanceType
        if isinstance(shape(receiver),InstanceType)and not self.final:
            owner=self.classes[shape(receiver).name]
            member=self.class_namespaces.lookup(owner,self.resolved_name(plan,node))
            if member is not None and(member.descriptor=='pending'or member.descriptor=='property'and not hasattr(member,'property_cell')):
                from .native_guard_flow import AnalysisPending
                raise AnalysisPending()
        if hasattr(self,'properties')and self.properties.access(plan,node,receiver,environment,'fset',value)is not None:return True
        if self.class_namespaces.assign_attribute(plan,node,receiver,value,environment):return True
        if not self.module_linker.module_receiver_kinds(shape(receiver),node.attr):return False
        result=self.cell(plan,node)
        for kind in self.module_linker.module_choices(receiver):
            field=self.module_linker.assign_export(kind,node.attr,node,value)
            self.namespace.contribute(result,field,node,force=True)
        self.remember(plan,node,result)
        return True

    def subscript_item(self,plan,node,owner,index,environment):
        from .native_linked_namespaces import analyze_item
        result=analyze_item(self,plan,node,owner,index,environment)
        return result if result is not None else super().subscript_item(plan,node,owner,index,environment)

    def target(self,plan,node,value,environment):
        if isinstance(node,ast.Attribute):
            parent=self.unit.parents.get(id(node))
            if isinstance(parent,ast.AugAssign)and parent.target is node:
                receiver=self.module_linker.attribute_receivers.get((plan.index,id(node)))
                if receiver is not None and self.attribute_target(plan,node,receiver,value,environment):return
        return super().target(plan,node,value,environment)

    def bind_name(self,plan,node,value,environment):
        if self.class_namespaces.bind_name(plan,node,value,environment):return
        return super().bind_name(plan,node,value,environment)

    def import_statement(self,plan,node,environment):
        linker=self.module_linker
        if self.unit.missing_import(node) is not None:
            from .native_abrupt_values import mark
            mark(self)
            self.exceptions.require(node)
            return None
        from .native_star_imports import analyze as analyze_star
        if analyze_star(self,plan,node,environment):return True
        bindings=self.unit.import_bindings(node)
        linker.imports[(plan.index,id(node))]=bindings
        for binding in bindings:
            requested=linker.modules[binding.module]
            parts=binding.module.split('.')
            for i in range(1,len(parts)+1):
                target=linker.modules['.'.join(parts[:i])]
                if target.number != 0 and target.initializer is not None:self.activate_frame(plan,node,target.initializer,environment)
            if binding.exported_name is None:value=linker.alias_value(binding)
            else:
                point=linker.completed_reexport(plan,requested,binding.exported_name)
                if point is None:
                    for child in binding.children:
                        if child.rpartition('.')[2]==binding.exported_name:
                            target=linker.modules[child]
                            if target.initializer is not None:self.activate_frame(plan,node,target.initializer,environment)
                value=linker.export_cell(requested.kind,binding.exported_name,node,context=(plan,environment))
                if point is not None:
                    linker.export_points[plan.index,id(node),requested.number,binding.exported_name]=point
                    value=point
            self.bind_name(plan,binding.node,value,environment)
            self.namespace.import_event(plan,binding.node,environment)
        return True

    def call(self,plan,node,environment):
        from .native_class_inheritance import analyze_super_call
        inherited=analyze_super_call(self,plan,node,environment)
        if inherited is not None:return inherited
        from .native_literal_keyword_calls import applies
        if applies(node):return super().call(plan,node,environment)
        from .native_module_attributes import analyze_argv_getattr,analyze_hasattr
        argv=analyze_argv_getattr(self,plan,node,environment)
        if argv is not None:return argv
        module_presence=analyze_hasattr(self,plan,node,environment)
        if module_presence is not None:return module_presence
        from .call_semantics import normalize_call,CallBindingError
        from .native_named_tuple_descriptors import analyze_call as analyze_field_get
        field_get=analyze_field_get(self,plan,node,environment)
        if field_get is not None:return field_get
        # The callable can widen during the fixed-point analysis. A direct
        # constructor certificate belongs to the current visit, not an earlier
        # iteration that had fewer possible bindings.
        self.module_linker.class_calls.pop((plan.index,id(node)),None)
        known=self.module_linker.pure_cell(plan,node.func,environment)
        if known is not None and known.root().tag is None and not self.final:
            self.expression(plan,node.func,environment)
            for argument in node.args:
                self.expression(plan,argument.value if isinstance(argument,ast.Starred) else argument,environment)
            for argument in node.keywords:self.expression(plan,argument.value,environment)
            return self.cell(plan,node)
        if known is not None and isinstance(known.root().tag,ClassReferenceType):
            if any(isinstance(argument,ast.Starred)for argument in node.args):
                return self.expanded_calls.analyze(plan,node,environment)
            reference=self.expression(plan,node.func,environment)
            # Evaluating the callee can resolve or widen the prior pure guess.
            # Capture the actual class before analyzing any argument effects.
            selected=reference.root().tag
            if not isinstance(selected,ClassReferenceType):
                return super().call(plan,node,environment)
            try:normalized=normalize_call(node)
            except CallBindingError as error:raise ClassUnsupported(node,str(error))from None
            arguments=[self.expression(plan,arg.expression,environment)for arg in normalized.positional]
            keywords=[(arg.name,self.expression(plan,arg.expression,environment))for arg in normalized.keywords]
            owner=self.class_namespaces.owners[selected.definition]
            result=self.class_namespaces.named_tuples.analyze_call(plan,node,owner,normalized,arguments,keywords)
            if result is not None:return result
            from .native_class_constructor_calls import analyze_invalid_direct
            invalid=analyze_invalid_direct(self,plan,node,owner,reference,normalized,arguments,keywords,environment)
            if invalid is not None:return invalid
            from .native_class_layout_specialization import select as select_layout
            owner=select_layout(self,plan,node,owner)
            owner.used=True
            owner.allocates=True
            result=self.cell(plan,node,"object",(self.class_key(owner),))
            constructor=owner.methods.get('__init__')
            if constructor is not None:self.bind_call(plan,node,constructor,[result]+arguments,keywords,environment)
            elif arguments or keywords:raise ClassUnsupported(node)
            self.module_linker.class_calls[(plan.index,id(node))]=owner
            return self.remember(plan,node,result)
        return super().call(plan,node,environment)


class LinkedEmitter(Emitter):
    def __init__(self,model,plan):
        super().__init__(model,plan)
        # Numeric primitives use the same original source location as the
        # surrounding frame, including errors inside imported functions.
        self.numeric.scope_code=self.location_code

    def rust_leaf(self,value,recurse):
        from .native_named_tuple_descriptors import FieldDescriptor
        from .native_typing_aliases import AnnotationAlias
        if isinstance(value, FieldDescriptor):return '()'
        if isinstance(value,AnnotationAlias)or getattr(value,'_native_typing_metadata',False):return 'NativeTypingSymbol'
        if isinstance(value,ModuleType):return "ClassModuleRef"
        if isinstance(value,ClassReferenceType):return "ClassClassRef"
        return super().rust_leaf(value,recurse)

    def location_code(self):
        from .native import _string
        from .native_source_filenames import reference
        return f"({reference(self.model,self.plan.source_unit.filename)},{_string(getattr(self,'logical_scope',self.plan.scope))})"

    def prepare_call_context(self,callee,receiver,constructor,defining_module=None,*,node=None):
        from .native_classes import InstanceType
        from .native_call_context_effects import incoming_module
        from .native_private_module_demands import module_unused
        if callee is not None and node is not None and module_unused(self,node,callee):return ""
        if constructor is None and callee is not None and not incoming_module(self.model,callee):return ""
        if defining_module is not None:return f"let class_scope=class_scope.with_module({defining_module});"
        if receiver is not None and isinstance(receiver.kind,InstanceType):
            if constructor is None and self.own_module_method(callee):return ""
            from .native_class_inheritance import method_module
            owner=self.model.classes[receiver.kind.name]
            module=method_module(owner,callee,receiver.code+'.borrow().class_definition')
            return f"let class_scope=class_scope.with_module({module}.clone());"
        return ""

    def own_module_method(self,callee):
        """A method defined in the caller's own source module already has its module view.

        Each linked source unit executes as exactly one module, and a class
        statement in that unit records that module.  A module body, and a body
        whose callers always supply its defining module, therefore already
        hold the method's module, so the receiver's class need not be read.
        """
        from .native_call_context_effects import incoming_module,source_plan
        if callee is None or getattr(self,'iterator_callback_context',None)is not None:return False
        unit=getattr(self.plan,'source_unit',None)
        if unit is None or getattr(source_plan(callee),'source_unit',None)is not unit:return False
        caller=source_plan(self.plan)
        return caller is not None and(self.model.is_module_plan(self.plan)or incoming_module(self.model,caller))

    def constructor_context_arguments(self,constructor,defining_class):
        if defining_class is None:raise ClassUnsupported(constructor.node,"a linked class call needs its captured defining class object")
        from .native_class_binding_contexts import borrowed_constructor
        return ['&('+defining_class+')'if borrowed_constructor(self.model,constructor)else'('+defining_class+').clone()']

    def truth(self,value,node=None,*,identity=None):
        from .native_typing_metadata import reject_observation
        reject_observation(value.kind,node or self.plan.node)
        if isinstance(value.kind,(ModuleType,ClassReferenceType)):return "true"
        return super().truth(value,node,identity=identity)

    def comparison(self,operator,left,right,node):
        from .native_typing_metadata import reject_observation
        reject_observation(left.kind,node);reject_observation(right.kind,node)
        from .native_unions import union_kind
        from .native import _Expression
        if union_kind(left.kind)or union_kind(right.kind):return super().comparison(operator,left,right,node)
        from .native_named_tuple_descriptors import FieldDescriptor
        if isinstance(left.kind, FieldDescriptor) and isinstance(right.kind, FieldDescriptor):
            if isinstance(operator, (ast.Eq, ast.NotEq, ast.Is, ast.IsNot)):
                equal = left.kind == right.kind
                test = not equal if isinstance(operator, (ast.NotEq, ast.IsNot)) else equal
                return '{let _=' + left.code + ';let _=' + right.code + ';' + str(test).lower() + '}'
        refs=(ModuleType,ClassReferenceType)
        if isinstance(left.kind,refs)or isinstance(right.kind,refs):
            if isinstance(operator,(ast.Eq,ast.NotEq,ast.Is,ast.IsNot)):
                equal=f"Rc::ptr_eq(&{left.code},&{right.code})"if type(left.kind)is type(right.kind)else"false"
                return f"!({equal})"if isinstance(operator,(ast.NotEq,ast.IsNot))else equal
            raise ClassUnsupported(node,"module/class reference ordering and containment need their corresponding Python protocols")
        return super().comparison(operator,left,right,node)

    def show(self,value,node=None,quoted=False):
        from .native_typing_metadata import reject_observation
        reject_observation(value.kind,node)
        from .native import _string
        from .native_named_tuple_descriptors import FieldDescriptor
        if isinstance(value.kind, FieldDescriptor):
            text = f'_tuplegetter({value.kind.index}, {value.kind.doc!r})'
            return _string(text) + '.to_owned()'
        if isinstance(value.kind,ModuleType):
            module=self.model.module_linker.by_number[value.kind.number]
            from .native_module_linking import names_rebound
            if module.origin=='main' and module.name in names_rebound(self.model):
                raise ClassUnsupported(node,'displaying the entry module requires its current __name__ when the binding changes',
                                       proof='entry module display metadata')
            if module.origin=='namespace':text=f"<module {module.name!r} (namespace) from {list(map(str,module.search_paths))!r}>"
            elif module.native_adapter:
                if module.name not in {'sys','builtins'}:
                    raise ClassUnsupported(node,'displaying this standard module needs its target-runtime import specification and origin; the canonical native operation adapter does not establish those metadata values',proof='standard module import metadata')
                text=f"<module {module.name!r} (built-in)>"
            else:text=f"<module {module.name!r} from {module.filename!r}>"
            return _string(text)+'.to_owned()'
        if isinstance(value.kind,ClassReferenceType):
            owner=next(owner for owner in self.model.classes.values()if owner.index==value.kind.definition)
            from .native_module_linking import names_rebound
            if owner.module_name in names_rebound(self.model):
                raise ClassUnsupported(node,'displaying the class requires its definition-time __module__ snapshot',
                                       proof='class display metadata')
            return _string(f"<class '{owner.module_name}.{self.model.class_namespaces.qualname(owner)}'>")+'.to_owned()'
        return super().show(value,node,quoted)

    def expression(self,node):
        if isinstance(node,ast.Attribute):
            from .native_function_defaults import emit_read
            default=emit_read(self,node)
            if default is not None:return default
            from .native_class_inheritance import emit_super_read
            inherited=emit_super_read(self,node)
            if inherited is not None:return inherited
            from .native_source_attribute_hooks import emit as emit_attribute_hook
            if (self.plan.index,id(node)) in getattr(self.model,'source_attribute_hooks',{}):
                return emit_attribute_hook(self,node,self.kind(node))
            cached=getattr(self.model,'cached_property_reads',{}).get((self.plan.index,id(node)))
            if cached is not None:
                from .native_cached_property import emit as cached_read
                before,owner=self.capture(self.expression(node.value))
                value=cached_read(self,node,owner,self.kind(node),cached)
                return Expression('{'+before+value.code+'}',value.kind)
        if isinstance(node,ast.Attribute)and hasattr(self.model,'properties')and(self.plan.index,id(node),'fget')in self.model.properties.accesses:
            before,owner=self.capture(self.expression(node.value))
            value=self.model.properties.emit_access(self,node,owner)
            return Expression('{'+before+value.code+'}',value.kind)
        from .native_source_function_descriptors import emit as function_descriptor
        descriptor=function_descriptor(self.model.class_namespaces,self,node)
        if descriptor is not None:return descriptor
        value=self.model.class_namespaces.named_tuples.emit_attribute(self,node)
        if value is not None:return value
        from .native_typing_metadata import registry
        metadata=registry(self.model).emit(self,node)
        if metadata is not None:return metadata
        if isinstance(node,ast.Name):
            from .native_source_class_cells import emit as emit_class_cell
            value=emit_class_cell(self,node)
            if value is not None:return value
            value=self.model.class_namespaces.emit_name(self,node)
            if value is not None:return value
        if isinstance(node,ast.Attribute):
            from .native_function_metadata import emit as emit_function_metadata
            metadata=emit_function_metadata(self,node)
            if metadata is not None:return metadata
        if isinstance(node,ast.Attribute)and((self.plan.index,id(node))in self.model.class_namespaces.attribute_reads
                or(self.plan.index,id(node))in getattr(self.model.class_namespaces,'metadata_reads',{})):
            before,receiver=self.capture(self.expression(node.value))
            value=self.model.class_namespaces.emit_attribute(self,node,receiver)
            return Expression("{"+before+value.code+"}",value.kind)
        if isinstance(node,ast.Subscript):
            from .native_linked_namespaces import emit_item
            value=emit_item(self,node)
            if value is not None:return value
        if isinstance(node,ast.Attribute):
            from .native_function_cache import method_site
            if method_site(self.model,node)is not None:return super().expression(node)
            owner_kind=self.kind(node.value)
            from .native_types import alternatives
            if self.model.module_linker.module_receiver_kinds(owner_kind,node.attr):
                before,owner=self.capture(self.expression(node.value))
                from .native_unions import project,union_kind
                wanted=self.kind(node)
                def branch(kind,code):
                    if kind=='none':return self.missing_module_attribute(node,wanted)
                    module=self.model.module_linker.by_number[kind.number]
                    if module.native_adapter and module.name=="sys"and node.attr in {"stdin","stdout","stderr"}:return '()'
                    value=self.export(Expression(code,kind),kind,node.attr,node)
                    return self.coerce(value,wanted,node)
                code=project(owner_kind,owner.code,branch)if union_kind(owner_kind)else branch(owner_kind,owner.code)
                return Expression("{"+before+code+"}",wanted)
        return super().expression(node)

    def special_reference(self,target):
        from .native_function_defaults import write_reference
        default=write_reference(self,target)
        if default is not None:return default
        if isinstance(target,ast.Attribute)and hasattr(self.model,'properties')and any((self.plan.index,id(target),slot)in self.model.properties.accesses for slot in('fget','fset')):
            before,owner=self.capture(self.expression(target.value))
            return before,('property',owner)
        if isinstance(target,ast.Attribute):
            from .native_types import alternatives
            kind=self.kind(target.value)
            if self.model.class_namespaces.class_choices(kind):
                setup,owner=self.capture(self.expression(target.value))
                return setup,('class_namespace',owner,self.model.resolved_name(self.plan,target))
            if self.model.module_linker.module_receiver_kinds(kind,target.attr):
                setup,owner=self.capture(self.expression(target.value))
                return setup,('module',owner,target.attr)
        return super().special_reference(target)

    def load_reference(self,reference,node,kind=None):
        if reference[0]=='field':
            cached=getattr(self.model,'cached_property_reads',{}).get((self.plan.index,id(node)))
            if cached is not None:
                from .native_cached_property import emit as cached_read
                return cached_read(self,node,reference[1],kind or self.kind(node),cached)
        if reference[0]=='property':return self.model.properties.emit_access(self,node,reference[1],wanted=kind)
        if reference[0]=='name':
            value=self.model.class_namespaces.emit_name(self,reference[1],kind)
            if value is not None:return value
        if reference[0]=='class_namespace':
            _,owner,name=reference
            return self.model.class_namespaces.emit_attribute(self,node,owner)
        if reference[0]!='module':return super().load_reference(reference,node,kind)
        _,owner,name=reference
        from .native_unions import project,union_kind
        wanted=kind or self.kind(node)
        def branch(choice,code):
            if choice=='none':return self.missing_module_attribute(node,wanted)
            return self.coerce(self.export(Expression(code,choice),choice,name,node),wanted,node)
        code=project(owner.kind,owner.code,branch)if union_kind(owner.kind)else branch(owner.kind,owner.code)
        return Expression(code,wanted)

    def store_reference(self,reference,value,node):
        if reference[0]=='positional_defaults':
            from .native_function_defaults import emit_write
            return emit_write(self,node,reference,value)
        if reference[0]=='property':return self.model.properties.emit_access(self,node,reference[1],'fset',value).code+';'
        if reference[0]=='class_namespace':
            from .native_unions import project,union_kind
            _,owner,name=reference
            def branch(kind,code):
                member=self.model.class_namespaces.member(self.model.class_namespaces.owners[kind.definition],name)
                return '{'+self.model.class_namespaces.emit_store(self,member,value,node,module=f'({code}).module')+'}'
            result=project(owner.kind,owner.code,branch)if union_kind(owner.kind)else branch(owner.kind,owner.code)
            return result+';'
        if reference[0]!='module':return super().store_reference(reference,value,node)
        _,owner,name=reference
        from .native_unions import project,union_kind
        def branch(kind,code):
            if kind=='none':return self.missing_module_attribute(node,'none',writing=True)
            module=self.model.module_linker.by_number[kind.number]
            key=self.model.unit.global_name(module.name,name)
            index=self.model.namespace.index(key)
            wanted=dict(self.model.namespace.fields())[key]
            from .native_globals_view import store
            mark=store(self,node,name=key)
            if mark:
                # The captured receiver can differ from this frame's module.
                mark=mark.replace('class_scope.globals',code)
            from .native_sys_argv import store as store_argv
            stored=store_argv(self,module,name,code,value,wanted,index,node,mark)
            if stored is not None:return stored
            return '{'+f'{code}.borrow_mut().value_{index}=Some({self.coerce(value,wanted,node)});'+mark+'}'
        code=project(owner.kind,owner.code,branch)if union_kind(owner.kind)else branch(owner.kind,owner.code)
        return code+';'

    def missing_module_attribute(self,node,wanted,*,writing=False):
        from .native import _string
        message=f"AttributeError: 'NoneType' object has no attribute '{node.attr}'"
        if writing:message+=' and no __dict__ for setting new attributes'
        message=_string(message)
        return self.at(f'Err::<{self.rust_type(wanted)},String>({message}.into())',node)

    def export(self,owner,kind,name,node,*,importing=False):
        from .native import _string
        module=self.model.module_linker.by_number[kind.number]
        if module.native_adapter and module.name=='sys'and name in {'stdin','stdout','stderr'}:
            return Expression('{let _='+owner.code+';()}', name)
        key=self.model.unit.global_name(self.model.module_linker.by_number[kind.number].name,name)
        index=self.model.namespace.index(key)
        wanted=dict(self.model.namespace.fields())[key]
        value=self.fresh()
        from .native_sys_argv import before_read as read_argv
        initial=read_argv(self,module,name,owner.code,node)
        result=(f"{{{initial}let {value}={owner.code}.borrow().value_{index}.clone();"
                f"{value}.ok_or_else(||class_module_export_error(&{owner.code},{_string(name)},{_string(repr(name))},{str(importing).lower()}))}}")
        loaded=self.at(result,node)
        point=self.model.module_linker.export_points.get((self.plan.index,id(node),kind.number,name))
        if point is not None:
            from .native_class_globals import narrow_binding
            return narrow_binding(self,node,wanted,shape(point),loaded)
        return Expression(loaded,wanted)

    def import_module(self,module,node):
        if module.number == 0:
            return 'class_scope.modules.borrow()[0].as_ref().unwrap().clone()'
        from .native_class_calls import call
        return call(self,f"class_import_{module.number}(class_scope.clone())",module.initializer,node)

    def emit_import(self,node):
        missing = self.model.unit.missing_import(node)
        if missing is not None:
            from .native import _string
            message = _string(f'ModuleNotFoundError: No module named {missing!r}')
            return self.at(f'Err::<(),String>({message}.to_owned())', node) + ';'
        from .native_star_imports import emit as emit_star
        star=emit_star(self,node)
        if star is not None:return star
        bindings=self.model.module_linker.imports[(self.plan.index,id(node))]
        linker=self.model.module_linker
        lines=[]
        if isinstance(node,ast.ImportFrom)and len(bindings)>1:
            # _handle_fromlist loads every missing child module before IMPORT_FROM
            # binds any name, so later children run first and can fail first.
            first=bindings[0];parts=first.module.split('.')
            for index in range(1,len(parts)+1):
                module=linker.modules['.'.join(parts[:index])]
                temporary=self.fresh()
                lines.append(f"let {temporary}={self.import_module(module,node)};")
            package=Expression(temporary,module.kind)
            for binding in bindings:
                if binding.exported_name is None:continue
                children=[linker.modules[child]for child in binding.children if child.rpartition('.')[2]==binding.exported_name]
                point=(self.plan.index,id(node),package.kind.number,binding.exported_name)
                if not children or point in linker.export_points:continue
                key=self.model.unit.global_name(binding.module,binding.exported_name)
                field=self.model.namespace.index(key)
                lines.append(f"if {package.code}.borrow().value_{field}.is_none(){{let _={self.import_module(children[0],node)};}}")
        for binding in bindings:
            parts=binding.module.split('.')
            target=None
            for index in range(1,len(parts)+1):
                module=linker.modules['.'.join(parts[:index])]
                temporary=self.fresh()
                lines.append(f"let {temporary}={self.import_module(module,node)};")
                if index==1:root=Expression(temporary,module.kind)
                if binding.exported_name is None and module.name==binding.bound_module:target=Expression(temporary,module.kind)
                if module.name==binding.module:loaded=Expression(temporary,module.kind)
            steps=linker.alias_steps.get(self.model.unit.ordinal(binding.node))
            if steps:
                target=root
                for name,result in steps:
                    before,owner=self.capture(target)
                    lines.append(before)
                    target=self.import_alias_step(owner,name,binding.node,shape(result))
            if binding.exported_name is not None:
                children=[linker.modules[child]for child in binding.children if child.rpartition('.')[2]==binding.exported_name]
                point=(self.plan.index,id(node),loaded.kind.number,binding.exported_name)
                if children and point not in linker.export_points:
                    child=children[0]
                    key=self.model.unit.global_name(binding.module,binding.exported_name)
                    field=self.model.namespace.index(key)
                    wanted=dict(self.model.namespace.fields())[key]
                    value=self.fresh()
                    fallback=self.coerce(Expression(self.import_module(child,node),child.kind),wanted,node)
                    code=(f"{{let {value}={loaded.code}.borrow().value_{field}.clone();"
                          f"if let Some(value)={value}{{value}}else{{{fallback}}}}}")
                    target=Expression(code,wanted)
                else:target=self.export(loaded,loaded.kind,binding.exported_name,node,importing=True)
            before,target=self.capture(target)
            lines.append(before)
            lines.append(self.assign_name(binding.node,target))
            from .native_globals_view import store
            lines.append(store(self,binding.node))
        return "".join(lines)

    def import_alias_step(self,owner,name,node,wanted):
        """IMPORT_FROM reads current attributes before its cache-only fallback."""
        from .native import _string
        from .native_unions import project,union_kind
        linker=self.model.module_linker
        def branch(kind,code):
            module=linker.by_number[kind.number]
            child=linker.modules.get(module.name+'.'+name)
            if child is None:
                return self.coerce(self.export(Expression(code,kind),kind,name,node,importing=True),wanted,node)
            key=self.model.unit.global_name(module.name,name)
            field=self.model.namespace.index(key)
            stored=dict(self.model.namespace.fields())[key]
            value=self.fresh();cached=self.fresh()
            fallback=self.coerce(Expression('module',child.kind),stored,node)
            error=f'class_module_export_error(&{code},{_string(name)},{_string(repr(name))},true)'
            missing=self.at(f'Err::<{self.rust_type(stored)},String>({error})',node)
            result=(f'{{let {value}={code}.borrow().value_{field}.clone();'
                    f'if let Some(value)={value}{{value}}else{{let {cached}={{class_scope.modules.borrow()[{child.number}].clone()}};'
                    f'if let Some(module)={cached}{{{fallback}}}else{{{missing}}}}}}}')
            return self.coerce(Expression(result,stored),wanted,node)
        code=project(owner.kind,owner.code,branch)if union_kind(owner.kind)else branch(owner.kind,owner.code)
        return Expression(code,wanted)

    def call(self,node):
        exec_plan=self.model.exec_plan(node)
        if exec_plan is not None:
            from .native_class_calls import call as plan_call
            from .native_module_annotations import emit_exec
            return Expression('{'+emit_exec(self,exec_plan)+'let _='+plan_call(self,f"class_function_{exec_plan.index}(class_scope.clone())",exec_plan,node)+';}','none')
        return self.linked_call(node)

    def linked_call(self,node):
        from .native_module_attributes import emit_argv_getattr,emit_hasattr
        argv=emit_argv_getattr(self,node)
        if argv is not None:return argv
        module_presence=emit_hasattr(self,node)
        if module_presence is not None:return module_presence
        from .native_class_inheritance import emit_super_call
        inherited=emit_super_call(self,node)
        if inherited is not None:return inherited
        from .native_named_tuple_descriptors import emit_call as emit_field_get
        field_get=emit_field_get(self,node)
        if field_get is not None:return field_get
        from .native_named_tuple_helpers import emit as emit_record_helper
        helper=emit_record_helper(self,node)
        if helper is not None:return helper
        record=self.model.class_namespaces.named_tuples.emit_call(self,node)
        if record is not None:return record
        record=self.model.class_namespaces.named_tuples.emit_method_call(self,node)
        if record is not None:return record
        owner=self.model.module_linker.class_calls.get((self.plan.index,id(node)))
        if owner is not None:
            from .native_class_binding_contexts import direct_constructor
            same_context=direct_constructor(self,node,owner)
            if same_context:
                before='';reference=Expression('class_defining_class',ClassReferenceType(owner.index))
            else:before,reference=self.capture(self.expression(node.func))
            from .native_class_inheritance import method_module
            constructor=owner.methods.get('__init__')
            module=method_module(owner,constructor,reference.code)
            result=self.call_user(node,constructor,constructor=owner,
                defining_module=None if same_context else module+'.clone()',defining_class=reference.code)
            from .native_tail_constructor_result import wrap
            wrap(self,node,before)
            return Expression("{"+before+result.code+"}",result.kind)
        return super().call(node)

    def statement(self,node):
        from .native_int_enum import publish as publish_enum
        enum=publish_enum(self,node)
        if enum is not None:return enum
        from .native_user_exceptions import is_definition
        if is_definition(self.model,node):return ""
        from .native_source_class_decorators import emit_application, site
        from .native_source_decorators import capture
        decorators=site(self,node) if isinstance(node,ast.ClassDef) else None
        prefix, captured=capture(self,decorators) if decorators is not None else ('', ())
        if decorators is not None and decorators.abrupt and not decorators.applications:
            from .native_abrupt_values import empty
            if empty(decorators.expressions[-1][1]):return prefix
        local=self.model.class_namespaces.local_definitions.get(node)
        if local is not None:
            from .native_class_inheritance import publication_fields
            base=publication_fields(self.model,local)
            value=f"Rc::new(ClassClassReference{{definition:{local.index},module:class_scope.globals.clone(){base}}})"
            return self.assign_name(node,Expression(value,ClassReferenceType(local.index)))
        result=prefix+self.model.class_namespaces.emit_prepare_definition(self,node)+super().statement(node)
        result+=self.model.class_namespaces.emit_definition(self,node)
        if isinstance(node,ast.ClassDef):
            key=self.model.definition_name(node)
            owner=self.model.classes[key]
            index=self.model.namespace.index(key)
            created=self.fresh()
            from .native_class_inheritance import publication_fields
            base=publication_fields(self.model,owner)
            value=f"Rc::new(ClassClassReference{{definition:{owner.index},module:class_scope.globals.clone(){base}}})"
            wanted=dict(self.model.namespace.fields())[key]
            from .native_published_metadata import publication
            from .native_source_class_cells import publication as publish_class_cell
            from .native_source_set_name import emit as set_names, store as store_class
            from .native_globals_view import store as mark_global
            names = set_names(self, node, owner, created)
            if names is None:names = self.model.properties.emit_publication(self, owner) if hasattr(self.model, 'properties') else ''
            parent = self.plan.class_body
            binding = self.model.class_namespaces.lookup(parent, self.model.resolved_name(self.plan, node)) if parent is not None else None
            value_ref=Expression(created+'.clone()',ClassReferenceType(owner.index))
            if decorators is not None:
                applied,value_ref=emit_application(self,node,owner,decorators,captured,created)
                names+=applied
            setup=(result + f'let {created}={value};' + publish_class_cell(self.model, owner, created)
                   + publication(self, owner, created) + names)
            if decorators is not None and decorators.abrupt:return setup
            stored=self.coerce(value_ref,wanted,node)
            publish = store_class(self, binding, 'class_scope.globals', index, stored)
            return (setup + publish + mark_global(self, node)
                    + self.model.class_namespaces.named_tuples.emit_retain_definition(self, node, owner, created))
        return result

    def assign_name(self,target,value):
        stored=self.model.class_namespaces.emit_assign_name(self,target,value)
        return super().assign_name(target,value)if stored is None else stored


def render_linked_runtime(model,source):
    """Render typed module cache/context support around shared native helpers."""
    from .native import _string
    from .native_class_calls import synchronous
    linker=model.module_linker
    emitter=model.emitter(model.module)
    fields=model.namespace.fields()
    defaults=model.namespace.default_fields()
    initialized=','.join(f'{prefix}_{index}:None'for prefix,items in(('value',fields),('default',defaults))for index in range(len(items)))
    if model.namespace.globals_observed:
        namespace_names,_=linker.namespace_names()
        initialized+=(','if initialized else'')+'present:['+','.join('false'for _ in namespace_names)+']'
    assert source.count('struct ClassGlobals{')==1
    from .native_source_class_cells import layout as class_cell_layout
    cell_fields,cell_initial=class_cell_layout(model)
    from .native_sys_argv import layout as argv_layout
    from .native_source_set_name import layout as set_name_layout
    argv_fields,argv_initial=argv_layout(model)
    cell_fields+=argv_fields;cell_initial+=argv_initial
    name_fields,name_initial=set_name_layout(model)
    cell_fields+=name_fields;cell_initial+=name_initial
    source=source.replace('struct ClassGlobals{',"struct ClassGlobals{class_module_id:usize,class_module_status:u8,class_pending_children:Vec<&'static str>,"+cell_fields,1)
    old='globals:Rc::new(RefCell::new(ClassGlobals{'+initialized+'}))'
    assert source.count(old)==1
    source=source.replace(old,'globals:class_globals,modules:class_modules',1)
    old='globals: Rc<RefCell<ClassGlobals>> }'
    assert source.count(old)==1
    source=source.replace(old,'globals: Rc<RefCell<ClassGlobals>>, modules: Rc<RefCell<Vec<Option<ClassModuleRef>>>> }',1)
    old='impl ClassScope {\n    fn new() -> Self {\n        Self {'
    assert source.count(old)==1
    source=source.replace(old,'impl ClassScope {\n    fn new() -> Self {\n        let class_globals=class_module_globals(0);\n'
        f'        let class_modules=Rc::new(RefCell::new(vec![None;{len(linker.modules)}]));\n'
        '        class_modules.borrow_mut()[0]=Some(class_globals.clone());\n'+model.callable_cells.linked_builtins.initialize_runtime()+ '        Self {',1)
    # A location is carried on every existing native error/call frame. The
    # original single-unit renderer and its helper signatures stay untouched.
    source=source.replace("function: &'static str, frames: Vec<(usize, &'static str)>",
                          'function: ClassLocation, frames: Vec<(usize, ClassLocation)>')
    source=source.replace("function: &'static str) -> Result<T, NativeError>",
                          'function: ClassLocation) -> Result<T, NativeError>')
    source=source.replace("function: &'static str)->NativeError",
                          'function: ClassLocation)->NativeError')
    source=source.replace("caller:&'static str",'caller:ClassLocation').replace("caller: &'static str",'caller:ClassLocation')
    source=source.replace(f'{_string(model.filename)},line,function);','function.0,line,function.1);')
    # Shared traceback printer (native_traceback.print_frames): frames carry (file, function).
    source=source.replace(f'({_string(model.filename)},line,function))','(function.0,line,function.1))')
    source=source.replace(f'({_string(model.filename)},error.line,error.function)','(error.function.0,error.line,error.function.1)')
    source=source.replace(f'{_string(model.filename)},error.line,error.function,error.message);',
                          'error.function.0,error.line,error.function.1,error.message);')
    implicit={module.number:[]for module in linker.modules.values()}
    if model.namespace.globals_observed:
        for module in linker.modules.values():
            for key in sorted(linker.namespace_initial_names(module)):
                implicit[module.number].append(f'globals.borrow_mut().present[{namespace_names.index(key)}]=true;')
    from .native_module_spec import ModuleSpec,SPEC
    for name,(number,value)in linker.implicit_values.items():
        index=model.namespace.index(name)
        kind=dict(fields)[name]
        if value is None:
            raw = Expression('()', 'none')
        elif isinstance(value,ModuleSpec):
            raw = Expression(f'{value.number}usize',SPEC)
        elif type(value) is bool:
            raw = Expression(str(value).lower(), 'bool')
        else:
            raw = Expression(f'NativeText::from({_string(value)})', 'str')
        code=emitter.coerce(raw,kind,model.tree)
        implicit[number].append(f'globals.borrow_mut().value_{index}=Some({code});')
    for name,(number,identity)in linker.implicit_members.items():
        index=model.namespace.index(name)
        kind=dict(fields)[name]
        raw=model.callable_cells.reference_expression(identity)
        code=emitter.coerce(raw,kind,model.tree)
        implicit[number].append(f'globals.borrow_mut().value_{index}=Some({code});')
    for name,(number,alias)in linker.annotation_aliases.items():
        index=model.namespace.index(name)
        raw=Expression('NativeTypingSymbol{case:0}',alias)
        code=emitter.coerce(raw,dict(fields)[name],model.tree)
        implicit[number].append(f'globals.borrow_mut().value_{index}=Some({code});')
    names=','.join(f'{module.number}=>({_string(module.name)},{_string(repr(module.name))},{_string(module.filename or "unknown location")},{_string(repr(module.filename or "unknown location"))},{str(module.possibly_shadowing).lower()},{str(module.shadowing_stdlib).lower()})'
                   for module in sorted(linker.modules.values(),key=lambda value:value.number))
    base_field=',base:Option<ClassClassRef>' if getattr(model,'class_ancestry_required',False) else ''
    if base_field and getattr(model,'multiple_class_bases',False):
        base_field+=',other_bases:Box<[ClassClassRef]>'
    support=(["#[derive(Clone,Copy)] struct NativeTypingSymbol{case:usize}"]if linker.annotation_aliases or getattr(model,'typing_metadata',None)and model.typing_metadata.records else[])+['type ClassLocation=(&\'static str,&\'static str);',
             'type ClassModuleRef=Rc<RefCell<ClassGlobals>>;',
             'struct ClassClassReference{definition:usize,module:ClassModuleRef'+base_field+'}',
             'type ClassClassRef=Rc<ClassClassReference>;',
             'impl ClassScope{fn with_module(&self,globals:ClassModuleRef)->Self{Self{control:self.control.clone(),io:self.io.clone(),globals,modules:self.modules.clone()}}}',
             'fn class_module_globals(module:usize)->ClassModuleRef{let globals=Rc::new(RefCell::new(ClassGlobals{class_module_id:module,class_module_status:if module==0{1}else{0},class_pending_children:Vec::new(),'+cell_initial+initialized+'}));match module{'+
             ','.join(f'{number}=>{{'+''.join(values)+'}'for number,values in sorted(implicit.items()))+',_=>unreachable!()}globals}',
             'fn class_module_export_error(globals:&ClassModuleRef,name:&str,name_repr:&str,importing:bool)->String{'
             'let (module,status,pending)={let values=globals.borrow();(values.class_module_id,values.class_module_status,values.class_pending_children.iter().any(|value|*value==name))};'
             'let (module,module_repr,file,file_repr,shadow,stdlib)=match module{'+names+',_=>unreachable!()};'
             'if importing{if stdlib{format!("ImportError: cannot import name {name_repr} from {module_repr} (consider renaming {file_repr} since it has the same name as the standard library module named {module_repr} and prevents importing that standard library module)")}else if status==0&&shadow{format!("ImportError: cannot import name {name_repr} from {module_repr} (consider renaming {file_repr} if it has the same name as a library you intended to import)")}else if status==0{format!("ImportError: cannot import name {name_repr} from partially initialized module {module_repr} (most likely due to a circular import) ({file})")}else{format!("ImportError: cannot import name {name_repr} from {module_repr} ({file})")}}'
             'else if stdlib{format!("AttributeError: module \'{module}\' has no attribute \'{name}\' (consider renaming \'{file}\' since it has the same name as the standard library module named \'{module}\' and prevents importing that standard library module)")}else if status==0&&shadow{format!("AttributeError: module \'{module}\' has no attribute \'{name}\' (consider renaming \'{file}\' if it has the same name as a library you intended to import)")}else if status==0{format!("AttributeError: partially initialized module \'{module}\' from \'{file}\' has no attribute \'{name}\' (most likely due to a circular import)")}else if pending{format!("AttributeError: cannot access submodule \'{name}\' of module \'{module}\' (most likely due to a circular import)")}else{format!("AttributeError: module \'{module}\' has no attribute \'{name}\'")}}']
    for module in sorted(linker.modules.values(),key=lambda value:value.number):
        if module.number==0:continue
        plan=module.initializer
        sync=synchronous(model,plan)
        body=(f'let cached={{class_scope.modules.borrow()[{module.number}].clone()}};'
              'if let Some(module)=cached{return Ok(module);}'
              f'let globals=class_module_globals({module.number});'
              f'class_scope.modules.borrow_mut()[{module.number}]=Some(globals.clone());')
        if plan is None:
            from .native_math_exports import initializer as math_initializer
            from .native_string_exports import initializer as string_initializer
            from .native_sys_constants import initializer as sys_initializer
            result=math_initializer(model,emitter,module)or string_initializer(model,emitter,module)or sys_initializer(model,emitter,module)or'Ok(())'
        else:
            result=f'class_function_{plan.index}(class_scope.with_module(globals.clone()))'+(''if sync else'.await')
        parent,_,child=module.name.rpartition('.')
        if parent in linker.modules:
            parent_module=linker.modules[parent]
            body+=(f'let class_parent={{class_scope.modules.borrow()[{parent_module.number}].clone()}};'
                   f'if let Some(parent)=&class_parent{{parent.borrow_mut().class_pending_children.push({_string(child)});}}')
        body+='let result:ClassResult<()>= '+result+';'
        if parent in linker.modules:
            body+='if let Some(parent)=class_parent{parent.borrow_mut().class_pending_children.pop();}'
        body+='match result{Ok(())=>{globals.borrow_mut().class_module_status=1;'

        parent,_,child=module.name.rpartition('.')
        if parent in linker.modules:
            parent_module=linker.modules[parent]
            key=model.unit.global_name(parent,child)
            index=model.namespace.index(key)
            kind=dict(fields)[key]
            value=emitter.coerce(Expression('globals.clone()',module.kind),kind,model.tree)
            body+=(f'let parent={{class_scope.modules.borrow()[{parent_module.number}].clone()}};'
                   f'if let Some(parent)=parent{{parent.borrow_mut().value_{index}=Some({value});}}')
            if model.namespace.globals_observed:
                body+=f'if let Some(parent)={{class_scope.modules.borrow()[{parent_module.number}].clone()}}{{parent.borrow_mut().present[{namespace_names.index(key)}]=true;}}'
        body+=('Ok(globals)},Err(error)=>{globals.borrow_mut().class_module_status=2;'
               f'let matching=class_scope.modules.borrow()[{module.number}].as_ref().is_some_and(|current|Rc::ptr_eq(current,&globals));'
               f'if matching{{class_scope.modules.borrow_mut()[{module.number}]=None;}}Err(error)}}}}')
        if sync:support.append(f'fn class_import_{module.number}(class_scope:ClassScope)->ClassResult<ClassModuleRef>{{{body}}}')
        else:support.append(f'fn class_import_{module.number}(class_scope:ClassScope)->ClassFuture<ClassModuleRef>{{Box::pin(async move{{{body}}})}}')
    from .native_math_calls import helpers as math_helpers
    support.append(math_helpers(model.integer,getattr(model,'native_math_functions',())))
    from .native_frame_heapq import runtime as heap_runtime
    support.append(heap_runtime(model))
    from .native_frame_bisect import runtime as bisect_runtime
    support.append(bisect_runtime(model))
    from .native_sys_argv import runtime as argv_runtime
    arguments_runtime=argv_runtime(model,emitter)
    if arguments_runtime:support.append(arguments_runtime)
    return source+'\n'+'\n'.join(support)


def generate_linked(program,integer,*,prune_output=True,diagnostic_out=None,string_mode='ascii'):
    from .native_classes import try_generate_classes
    from .frontend import native_namespace_diagnostic
    from .diagnostics import Diagnostic
    from .native_module_linking import has_relative_imports
    for unit in program.units:
        namespace_error=native_namespace_diagnostic(unit,mutable_module_name=True)
        if namespace_error is not None:
            if diagnostic_out is not None:diagnostic_out.append(namespace_error)
            return None
        for binding in unit.bindings:
            if (unit.is_module_scope(binding.owner)and binding.role not in {'load','parameter'}
                    and (binding.name in UNIMPLEMENTED_IMPORT_METADATA
                         or binding.name=='__package__' and has_relative_imports(unit))):
                node=unit.nodes[binding.node]
                if diagnostic_out is not None:diagnostic_out.append(Diagnostic(
                    f"changing import metadata binding {binding.name!r} needs dynamic module-spec/relative-import resolution, which is not implemented on the linked native path",unit.filename,node.line,node.column,'E006'))
                return None
    linked=LinkedProgram.from_program(program)
    factory=lambda tree,filename,integer,trusted_imports,**kwargs:LinkedModel(linked,filename,integer,kwargs['string_mode'])
    return try_generate_classes(program.main.source,program.main.filename,integer,unit=linked.unit,
        prune_output=prune_output,diagnostic_out=diagnostic_out,string_mode=string_mode,model_factory=factory)
