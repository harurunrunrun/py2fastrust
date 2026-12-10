"""Link official source units without copying or rewriting their Python ASTs.

The metadata view gives node/scope identities a program-wide address space.
Original source units remain available for signatures, source locations and
the defining namespace of functions, classes and closures.
"""
from __future__ import annotations

import ast
import builtins
import sys
from pathlib import Path
from dataclasses import dataclass,replace
from types import MappingProxyType

from .frontend import Binding,Symbol


_TOKENS=(ast.operator,ast.unaryop,ast.boolop,ast.cmpop,ast.expr_context)
_MODULE_INITIAL_NAMES=frozenset({'__name__','__doc__','__package__','__loader__','__spec__','__file__','__cached__','__builtins__','__annotations__','__path__'})
_DEFAULT_BUILTINS=(frozenset(vars(builtins))|{"__debug__","exit","quit"})-_MODULE_INITIAL_NAMES
_BUILTIN_BOOLEAN_EXPORTS = {('typing', 'TYPE_CHECKING'): False}
UNIMPLEMENTED_IMPORT_METADATA=frozenset({'__spec__','__loader__','__cached__','__path__'})


def has_relative_imports(unit):
    return any(isinstance(node,ast.ImportFrom)and node.level for node in ast.walk(unit.tree))
ANNOTATION_METADATA=frozenset({'__annotations__','__annotate__'})


class QualifiedName(str):
    """An internal binding key retaining its original diagnostic spelling."""
    def __new__(cls,value,module,name):
        result=str.__new__(cls,value)
        result.module_name=module
        result.python_name=name
        result.display_name=name if module=='__main__'else module+'.'+name
        return result


@dataclass(frozen=True)
class BindingIdentity:
    module: str
    owner: int
    name: str


@dataclass(frozen=True)
class ImportBinding:
    """One import result bound to its actual lexical destination."""
    node: ast.alias
    name: str
    module: str
    exported_name: str|None
    children: tuple[str,...]=()
    bound_module: str|None=None


@dataclass(frozen=True)
class LinkedProgram:
    program: object
    unit: object

    @classmethod
    def from_program(cls,program):return cls(program,LinkedUnit(program))


def native_adapter_module_names(program):
    from .module_catalog import VENDORED_MODULES
    return frozenset(module.name for module in program.modules
        if module.origin=='builtin'or module.origin=='vendored'and module.name in VENDORED_MODULES
        and module.name in program.native_imports)


class LinkedUnit:
    """Read-only metadata for original AST roots in separate Python modules.

    ``tree`` is deliberately only the original main AST. Cross-unit consumers
    must use ``source_units`` / ``iter_nodes`` rather than concatenate ASTs.
    Operator/context singletons have no unique source identity and are omitted
    from that source-node iterator; operators remain on their original nodes.
    """
    def __init__(self,program):
        from .native_star_imports import Catalog
        self.star_imports=Catalog(program)
        self.program=program
        self.main=program.main
        self.source_units=tuple(program.units)
        self.native_adapter_modules=native_adapter_module_names(program)
        self.executable_source_units=tuple(unit for unit in self.source_units if unit.name not in self.native_adapter_modules)
        self.source=self.main.source
        self.filename=self.main.filename
        self.name=self.main.name
        self.package=self.main.package
        self.tree=self.main.tree
        self.table=self.main.table
        self.future_flags=self.main.future_flags
        self.native_imports=self.main.native_imports
        self._unit_numbers={unit.name:i for i,unit in enumerate(self.source_units)}
        # exec(<literal>) code runs in the main module's globals: its module
        # level names are main module names, and it is not a module object.
        self.exec_units=dict(getattr(program,'exec_units',()))
        executed=set(self.exec_units.values())
        self.module_numbers={}
        for unit in self.source_units:
            if unit.name not in executed:self.module_numbers[unit.name]=len(self.module_numbers)
        for name in executed:self.module_numbers[name]=self.module_numbers[self.main.name]
        for module in program.modules:
            if module.name not in self.module_numbers:self.module_numbers[module.name]=len(set(self.module_numbers.values()))
        self._units_by_name={unit.name:unit for unit in self.source_units}
        self._node_units={}
        self._scope_units={}
        self._display_names={}
        self._raw_bindings={}
        self._binding_by_node={}
        self._source_nodes=[]
        self.parents={id(child):parent for unit in self.source_units for parent in ast.walk(unit.tree)
                      for child in ast.iter_child_nodes(parent)if not isinstance(child,_TOKENS)}
        ordinals={};definitions={};names={};signatures={};scopes=[];nodes=[];bindings=[];imports=[];roots={}
        self._offsets={}
        node_offset=scope_offset=0
        for unit in self.source_units:
            self._offsets[unit.name]=(node_offset,scope_offset)
            roots[unit.name]=scope_offset
            shared=(unit,)if unit is not self.main and unit.name not in self.exec_units.values()else tuple(
                value for value in self.source_units if value is self.main or value.name in self.exec_units.values())
            module_writes={binding.name for member in shared for binding in member.bindings
                           if member.scopes[binding.owner].kind=="module" and binding.role not in {"load","parameter"}}
            for member in shared:module_writes.update(self.star_imports.module_writes.get(member.name,()))
            raw_bindings={binding.node:binding for binding in unit.bindings}
            for node in ast.walk(unit.tree):
                if isinstance(node,_TOKENS):continue
                if id(node)in self._node_units:
                    raise ValueError("a source AST node belongs to more than one source unit")
                self._node_units[id(node)]=unit
                self._source_nodes.append(node)
                ordinals[id(node)]=node_offset+unit.ordinal(node)
                binding=raw_bindings.get(unit.ordinal(node))
                if binding is not None:self._raw_bindings[id(node)]=binding
                try:raw=unit.name_for(node)
                except KeyError:
                    if binding is None:continue
                    raw=binding.name
                if binding is not None and unit.scopes[binding.owner].kind=="module":
                    raw=self._global_name(unit,raw,module_writes)
                names[id(node)]=raw
            for scope in unit.scopes:
                self._scope_units[scope_offset+scope.ordinal]=unit
                symbols=tuple(Symbol(self._global_name(unit,value.name,module_writes),value.flags)
                              if scope.kind=="module"or value.has("global")else value
                              for value in scope.symbols)
                scopes.append(replace(scope,ordinal=scope.ordinal+scope_offset,
                    parent=None if scope.parent is None else scope.parent+scope_offset,
                    children=tuple(value+scope_offset for value in scope.children),symbols=symbols))
            for node in unit.nodes:
                nodes.append(replace(node,ordinal=node.ordinal+node_offset,scope=node.scope+scope_offset))
            for binding in unit.bindings:
                name=self._global_name(unit,binding.name,module_writes)if unit.scopes[binding.owner].kind=="module"else binding.name
                linked=Binding(name,binding.role,binding.scope+scope_offset,binding.owner+scope_offset,binding.node+node_offset)
                bindings.append(linked)
                self._binding_by_node[linked.node]=linked
            from .native_star_imports import implicit_bindings
            bindings.extend(implicit_bindings(self,unit,node_offset,scope_offset))
            imports.extend(replace(item,node=item.node+node_offset)for item in unit.imports)
            definitions.update({identity:value+scope_offset for identity,value in unit.definition_scopes.items()})
            signatures.update(unit.function_signatures)
            node_offset+=len(unit.nodes)
            scope_offset+=len(unit.scopes)
        self.scopes=tuple(scopes)
        self.nodes=tuple(nodes)
        self.bindings=tuple(bindings)
        self.imports=tuple(imports)
        self.module_roots=MappingProxyType(roots)
        self.node_ordinals=MappingProxyType(ordinals)
        self.definition_scopes=MappingProxyType(definitions)
        self.resolved_names=MappingProxyType(names)
        self.function_signatures=MappingProxyType(signatures)

    def _global_name(self,unit,name,writes):
        # A genuinely unshadowed builtin remains a builtin lookup. Every other
        # global name belongs to one module, including unbound names. A NUL
        # prefix cannot collide with any Python identifier in a local scope.
        if name in _DEFAULT_BUILTINS and name not in writes:return name
        result=QualifiedName(f"\0module:{self.module_numbers[unit.name]}:{name}",unit.name,name)
        self._display_names[result]=name
        return result

    def global_name(self,module,name):
        result=QualifiedName(f"\0module:{self.module_numbers[module]}:{name}",module,name)
        self._display_names[result]=name
        return result

    def display_name(self,name):return self._display_names.get(name,name)

    def ordinal(self,node):return self.node_ordinals[id(node)]

    def original_unit(self,node):return self._node_units[id(node)]

    def original_ordinal(self,node):return self.original_unit(node).ordinal(node)

    def definition_key(self,node):return self.original_unit(node).name,self.original_ordinal(node)

    def is_module_scope(self,scope_id):return self.scopes[scope_id].kind=="module"

    def unit_for_scope(self,scope_id):return self._scope_units[scope_id]

    def scope_for(self,node):
        unit=self.original_unit(node)
        if node is unit.tree:return self.scopes[self.module_roots[unit.name]]
        return self.scopes[self.definition_scopes[id(node)]]

    def name_for(self,node):return self.resolved_names[id(node)]

    def signature_for(self,node):return self.function_signatures[id(node)]

    def binding_for(self,node):return self._binding_by_node.get(self.ordinal(node))

    def binding_identity(self,node):
        binding=self.binding_for(node)
        if binding is None:return None
        owner_unit=self.unit_for_scope(binding.owner)
        return BindingIdentity(owner_unit.name,binding.owner,self.display_name(binding.name))

    def iter_nodes(self,*,executable_only=False):
        if not executable_only:return iter(self._source_nodes)
        return (node for node in self._source_nodes if self.original_unit(node).name not in self.native_adapter_modules)

    def iter_bindings(self,*,executable_only=False):
        if not executable_only:return iter(self.bindings)
        return (binding for binding in self.bindings if self.unit_for_scope(binding.scope).name not in self.native_adapter_modules)

    def check_identity(self,source,filename):self.main.check_identity(source,filename)

    def import_bindings(self,node):
        unit=self.original_unit(node)
        records=[item for item in unit.imports if item.node==unit.ordinal(node)]
        if len(records) == 1 and records[0].origin == 'missing':return ()
        if isinstance(node,ast.Import):
            if len(records)!=len(node.names):raise ValueError("resolved import record count does not match source")
            return tuple(ImportBinding(alias,self.name_for(alias),record.module,None,
                                       bound_module=record.module if alias.asname else record.module.split('.')[0])
                         for alias,record in zip(node.names,records))
        if isinstance(node,ast.ImportFrom):
            if len(records)!=1:raise ValueError("from import has no unique resolved import record")
            record=records[0]
            if any(alias.name=='*'for alias in node.names):
                return tuple(ImportBinding(node.names[0],self.global_name(unit.name,name),record.module,name,record.children)
                             for name in self.star_imports.table(node).names)
            # IMPORT_FROM mangles a private member name inside a class body or method.
            from .frontend import private_name
            owner=self._private_owner(node)
            return tuple(ImportBinding(alias,self.name_for(alias),record.module,private_name(alias.name,owner),record.children)for alias in node.names)
        raise TypeError("expected an import statement")

    def missing_import(self, node):
        unit = self.original_unit(node)
        ordinal = unit.ordinal(node)
        return next((item.module for item in unit.imports if item.node == ordinal and item.origin == 'missing'), None)

    def _private_owner(self,node):
        current=self.parents.get(id(node))
        while current is not None:
            if isinstance(current,ast.ClassDef):return current.name
            current=self.parents.get(id(current))
        return None


@dataclass(frozen=True)
class ModuleType:
    number: int
    _native_reference_cloneable=True
    _native_stored_reference=True

    @property
    def _native_kind_tag(self):return f"linked_module_{self.number}"


@dataclass(frozen=True)
class ClassReferenceType:
    definition: int
    _native_reference_cloneable=True
    _native_stored_reference=True

    @property
    def _native_kind_tag(self):return f"linked_class_{self.definition}"


@dataclass
class ModulePlan:
    name: str
    number: int
    source_unit: object
    origin: str
    package: bool
    filename: str|None
    initializer: object=None
    native_adapter: bool=False
    possibly_shadowing: bool=False
    shadowing_stdlib: bool=False
    search_paths: tuple=()

    @property
    def kind(self):return ModuleType(self.number)


class ModuleLinker:
    context_type="ClassModuleRef"
    def __init__(self,linked):
        self.linked=linked
        self.unit=linked.unit
        self.modules={}
        metadata={module.name:module for module in linked.program.modules}
        units={unit.name:unit for unit in self.unit.source_units}
        for name,number in self.unit.module_numbers.items():
            if name in self.unit.exec_units.values():continue
            source=None if name in self.unit.native_adapter_modules else units.get(name)
            record=metadata.get(name)
            self.modules[name]=ModulePlan(name,number,source,
                record.origin if record is not None else"main",
                record.package if record is not None else source.package,
                record.filename if record is not None else source.filename,
                native_adapter=name in self.unit.native_adapter_modules)
            module=self.modules[name]
            if module.origin=='user'and module.filename is not None:
                origin=Path(module.filename)
                directory=origin.parent.parent if origin.name=='__init__.py'else origin.parent
                module.possibly_shadowing=directory.resolve()==Path(self.unit.filename).resolve().parent
                module.shadowing_stdlib=module.possibly_shadowing and name in sys.stdlib_module_names
            if record is not None:module.search_paths=record.search_paths
        self.by_number={module.number:module for module in self.modules.values()}
        self.class_calls={}
        self.attribute_receivers={}
        self.globals_items={}
        self.imports={}
        self.alias_steps={}
        self.implicit_values={}
        self.implicit_members={}
        self.export_points={}
        self.reexports={}
        self.annotation_aliases={}
        self.model=None

    @staticmethod
    def capture_context(emitter):return "class_scope.globals.clone()"

    @staticmethod
    def call_context(emitter,context):return f"let class_scope=class_scope.with_module({context});"

    def pure_cell(self,plan,node,environment):
        """Read solved descriptors without evaluating an expression's effects."""
        from .native_classes import Cell,shape
        from .native_types import union_type
        if isinstance(node,ast.Name):
            from .native_source_class_cells import analyze as analyze_class_cell
            value=analyze_class_cell(self.model,plan,node)
            if value is not None:return value
            name=self.model.resolved_name(plan,node)
            if name in environment:return environment[name]
            values=self.model.namespace.incoming.get(name,{})
            known=[shape(value)for value in values.values()if shape(value)is not None]
            if known:return self.model.cell_for_kind(union_type(*known))
        if isinstance(node,ast.Attribute):
            receiver=self.pure_cell(plan,node.value,environment)
            registry=getattr(self.model,"class_namespaces",None)
            if receiver is not None and registry is not None:
                value=registry.pure_attribute(receiver,self.model.resolved_name(plan,node),node)
                if value is not None:return value
            if receiver is not None and self.module_receiver_kinds(shape(receiver),node.attr):
                choices=[shape(self.export_cell(kind,node.attr,node,activate=False))for kind in self.module_choices(receiver)]
                if all(choice is not None for choice in choices):return self.model.cell_for_kind(union_type(*choices))
        return self.model.records.get((plan.index,id(node)))

    def completed_reexport(self, plan, module, name):
        """The original binding after an acyclic package imports its own child export."""
        from .native_classes import Cell
        owner = self.unit.original_unit(plan.node).name
        key = owner, module.name, name
        if key not in self.reexports:
            self.reexports[key] = self._reexport_target(owner, module, name)
        alias = self.reexports[key]
        if alias is None:return None
        # Keep the binding flow cell when the child or initializer has not yet
        # run through the inference worklist. The permanent field also stores
        # the temporary child module published before this assignment.
        return self.model.namespace.module_points.setdefault(id(alias), Cell())

    def _reexport_target(self, owner, module, name):
        source = module.source_unit
        if not module.package or source is None or owner == module.name or owner.startswith(module.name+'.'):
            return None
        child_name = module.name+'.'+name
        if child_name not in self.modules:return None
        candidates = []
        for statement in source.tree.body:
            if not isinstance(statement, ast.ImportFrom):continue
            for binding in self.unit.import_bindings(statement):
                if binding.module == child_name and binding.name == self.unit.global_name(module.name,name):
                    candidates.append(binding.node)
        if len(candidates) != 1:return None
        alias = candidates[0]
        original = source.ordinal(alias)
        if any(row.name == name and source.is_module_scope(row.owner)
               and row.role not in {'load','parameter'} and row.node != original for row in source.bindings):
            return None

        # The package field stays at that assignment if there are no later
        # dynamic namespace mutations or a load through a partial import.
        dynamic = {'exec','eval','__import__','setattr','delattr','vars','globals','__dict__','modules','import_module'}
        for unit in self.unit.executable_source_units:
            for node in ast.walk(unit.tree):
                if isinstance(node,ast.Name) and node.id in dynamic:return None
                if isinstance(node,ast.Attribute) and (node.attr in dynamic or
                        node.attr == name and isinstance(node.ctx,(ast.Store,ast.Del))):return None
                if isinstance(node,ast.ImportFrom) and any(imported.name == '*' for imported in node.names):
                    return None
        pending = [module.name]
        seen = set()
        while pending:
            requested = pending.pop()
            if requested in seen:continue
            seen.add(requested)
            current = self.modules.get(requested)
            if current is None or current.source_unit is None:continue
            for record in current.source_unit.imports:
                imports = (record.module,*record.children)
                if owner in imports or module.name in imports:return None
                pending.extend(imports)
        return alias

    def export_cell(self,kind,name,node,*,activate=True,context=None):
        from .native_classes import Cell
        from .native_module_annotations import NAMES as annotation_names,possible as annotation_presence
        module=self.by_number[kind.number]
        key=self.unit.global_name(module.name,name)
        if name=='__all__':
            from .native_star_imports import guard_export_change
            guard_export_change(self.model,kind,name,node)
        if name in ANNOTATION_METADATA or name in annotation_names and name in annotation_presence(self.model,module):
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,f"module attribute {name!r} uses its lazy annotation descriptor, defining-namespace evaluation and cache protocol; that metadata-object protocol is not implemented on the linked native path",proof='module lazy annotation descriptor')
        spec_seeded=name=='__spec__' and key in self.implicit_values
        if name in UNIMPLEMENTED_IMPORT_METADATA and not spec_seeded or name=='__dict__':
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,f"module metadata attribute {name!r} needs its Python import-spec/namespace object representation; that protocol is not implemented on the linked native path")
        if module.native_adapter and module.name=="sys"and name in {"stdin","stdout","stderr"}:return Cell(name)
        if module.native_adapter:
            self.seed_native_member(self.model.callable_cells,module,name)
        if activate and module.native_adapter and module.name=='builtins':
            from .native_builtin_namespace_points import require_replacement
            require_replacement(self.model,module,name,node,context)
        hook=self.unit.global_name(module.name,'__getattr__')
        if hook in self.model.namespace.incoming and name not in {'__name__','__package__','__doc__','__file__'}and not spec_seeded and not _always_bound(module,name):
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,"this module defines __getattr__; missing-export lookup needs its Python module fallback-call protocol, which is not implemented on the linked native path")
        if module.native_adapter and key not in self.model.namespace.incoming:
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,f"the canonical builtin module {module.name!r} needs a typed adapter for member {name!r}; that member's native value/call protocol is not implemented")
        if activate:self.model.namespace.active.add(key)
        value=self.model.namespace.refresh(key,node)
        from .native_sys_argv import matches as argv_data
        if activate and context is not None and argv_data(self.model,module,name):
            from .native_sys_argv import point as argv_point
            point=argv_point(self,module,name,context[0],node)
            site=(context[0].index,id(node),module.number,name)
            if point is not None:
                self.export_points[site]=point
                return point
            self.export_points.pop(site,None)
        if activate and module.native_adapter and module.name=='builtins'and context is not None:
            from .native_builtin_namespace_points import replacement
            point=replacement(self.model,context[0],node,module,name)
            site=(context[0].index,id(node),module.number,name)
            if point is not None:
                self.export_points[site]=point
                return point
            self.export_points.pop(site,None)
        return value

    @staticmethod
    def module_choices(value):
        from .native_classes import shape
        from .native_types import alternatives
        kind=shape(value)
        if kind is None:return ()
        choices=alternatives(kind)
        return tuple(choice for choice in choices if isinstance(choice,ModuleType))

    @staticmethod
    def module_receiver_kinds(kind,name):
        from .native_types import alternatives
        choices=alternatives(kind)
        # None has no user-replaceable attribute dictionary. Missing members
        # on its canonical builtin MRO have an ordinary AttributeError path.
        missing_none=all(name not in vars(owner)for owner in type(None).__mro__)
        if any(isinstance(choice,ModuleType)for choice in choices)and all(
                isinstance(choice,ModuleType)or choice=='none'and missing_none for choice in choices):return choices
        return ()

    def assign_export(self,kind,name,node,value):
        from .native_star_imports import guard_export_change
        guard_export_change(self.model,kind,name,node,writing=True)
        from .native_classes import ClassUnsupported
        from .native_module_annotations import NAMES as annotation_names,possible as annotation_presence
        module=self.by_number[kind.number]
        if name=='__annotate__'or name in annotation_names and name in annotation_presence(self.model,module):
            raise ClassUnsupported(node,f'assigning module.{name} requires its annotation object or descriptor protocol, which is not implemented on this native path',proof='module annotation descriptor assignment')
        if name=='__package__' and (module.source_unit is None or module.native_adapter or has_relative_imports(module.source_unit)):
            raise ClassUnsupported(node,'changing __package__ requires a linked source module without relative imports; resolving relative imports through runtime package values is unsupported',proof='fixed relative import package')
        if name in UNIMPLEMENTED_IMPORT_METADATA|{'__dict__'}:
            raise ClassUnsupported(node,'changing this module import-metadata attribute needs its dynamic namespace/import protocol',proof='module import metadata mutation')
        if module.native_adapter and module.name=='sys'and name in {'stdin','stdout','stderr'}and not(
                name in {'stdin','stdout'}and _none_value(value)and _streams_unused(self.unit)):
            direction='read'if name=='stdin'else'write/flush'
            raise ClassUnsupported(node,f'replacing sys.{name} requires a stored stream-object identity and {direction} dispatch; the canonical standard-stream adapter does not implement replacement streams',proof='replaceable standard stream identity')
        from .native_sys_argv import seed as seed_argv
        seed_argv(self,module,name)
        key=self.unit.global_name(module.name,name)
        namespace=self.model.namespace
        namespace.incoming.setdefault(key,{})[("module_attribute_write",self.unit.ordinal(node))]=value
        namespace.active.add(key)
        return namespace.refresh(key,node)

    def alias_value(self,binding):
        from .native_classes import Cell,ClassUnsupported,shape
        parts=binding.module.split('.')
        if not binding.node.asname or len(parts)==1:return Cell(self.modules[binding.bound_module].kind)
        current=Cell(self.modules[parts[0]].kind)
        steps=[]
        for name in parts[1:]:
            from .native_types import alternatives
            if not all(isinstance(kind,ModuleType)for kind in alternatives(shape(current))):
                raise ClassUnsupported(binding.node,'this dotted import traverses a non-module replacement object; its IMPORT_FROM attribute/namespace protocol is not implemented',proof='dotted import alias current parent value')
            result=Cell()
            for kind in self.module_choices(current):
                value=self.export_cell(kind,name,binding.node)
                self.model.namespace.contribute(result,value,binding.node,force=True)
            steps.append((name,result))
            current=result
        self.alias_steps[self.unit.ordinal(binding.node)]=tuple(steps)
        return current

    def seed_namespaces(self):
        from .native_classes import Cell
        from .native_module_spec import ModuleSpec,SPEC,uses_spec
        namespace=self.model.namespace
        needs_specs=any(uses_spec(unit) for unit in self.unit.executable_source_units)
        for module in self.modules.values():
            values={'__name__':module.name,
                    '__package__':None if module.origin=="main"else module.name if module.package else module.name.rpartition('.')[0]}
            if module.source_unit is not None:values['__doc__']=ast.get_docstring(module.source_unit.tree,clean=False)
            elif module.origin=='namespace':values.update({'__doc__':None,'__file__':None})
            if module.source_unit is not None:values['__file__']=module.filename
            if needs_specs and (module.source_unit is not None or module.origin=='namespace'):
                values['__spec__']=None if module.origin=='main' else ModuleSpec(module.number)
            for name,value in values.items():
                key=self.unit.global_name(module.name,name)
                kind=SPEC if isinstance(value,ModuleSpec) else 'none' if value is None else 'str'
                namespace.incoming.setdefault(key,{})[("module_implicit",module.number)]=Cell(kind)
                namespace.active.add(key)
                self.implicit_values[key]=(module.number,value)
            parent,_,child=module.name.rpartition('.')
            if parent in self.modules:
                key=self.unit.global_name(parent,child)
                namespace.incoming.setdefault(key,{})[("module_child",module.number)]=Cell(module.kind)
                namespace.active.add(key)
        for name in namespace.active:namespace.refresh(name,self.model.tree)

    def seed_native_member(self,provider,module,name):
        """Populate a reachable trusted export with the common callable carrier."""
        export = module.name, name
        if module.origin == 'builtin' and export in _BUILTIN_BOOLEAN_EXPORTS:
            from .native_classes import Cell

            key = self.unit.global_name(module.name, name)
            if key not in self.implicit_values:
                namespace = self.model.namespace
                namespace.incoming.setdefault(key, {})[('native_boolean_export', name)] = Cell('bool')
                namespace.active.add(key)
                self.implicit_values[key] = module.number, _BUILTIN_BOOLEAN_EXPORTS[export]
            return
        from .native_sys_argv import seed as seed_argv
        if seed_argv(self,module,name):return
        from .native_math_exports import seed as seed_math_constant
        if seed_math_constant(self,module,name):return
        from .native_string_exports import seed as seed_string_constant
        if seed_string_constant(self,module,name):return
        from .native_sys_constants import seed as seed_sys_constant
        if seed_sys_constant(self,module,name):return
        from .native_typing_aliases import seed_alias
        if seed_alias(self,module,name):return
        from .native_module_calls import BuiltinRef
        from .references import BuiltinIdentity
        from .native_builtin_identities import names as builtin_value_names
        if module.name=='builtins'and name in builtin_value_names():
            from .native_classes import Cell
            identity=BuiltinIdentity(name)
            from .native_type_objects import builtin_value
            special=builtin_value(self.model,identity)
            if special is None:provider.builtin_used.add(identity)
            value=provider.canonical_builtin_cells.setdefault(identity,special if special is not None else Cell("function",(identity,)))
            self.model.namespace.flow_cells.add(value.root())
        else:
            adapter=provider.member_adapters.get(module.name)
            if adapter is None or name not in adapter.NAMES:return
            identity=BuiltinRef(module.name,name)
            value=provider.member_value(identity)
        key=self.unit.global_name(module.name,name)
        self.model.namespace.incoming.setdefault(key,{})[("native_member",identity)]=value
        self.model.namespace.active.add(key)
        self.model.namespace.refresh(key,self.model.tree)
        self.implicit_members[key]=(module.number,identity)

    def namespace_initial_names(self,module):
        from .native_module_annotations import initial as annotation_presence
        names={'__name__','__doc__','__package__','__loader__','__spec__','__builtins__'}
        names.update(annotation_presence(self.model,module.source_unit))
        if module.filename is not None or module.origin=='namespace':names.update({'__file__','__cached__'})
        from .native_sys_argv import matches as argv_data
        if argv_data(self.model,module,'argv'):names.add('argv')
        names.update(name for origin, name in _BUILTIN_BOOLEAN_EXPORTS
                     if origin == module.name and self.unit.global_name(origin, name) in self.implicit_values)
        names.update(row.name for row in getattr(self.model,'math_constant_data',{}).values()if row.module.number==module.number)
        if module.package:names.add('__path__')
        return {self.unit.global_name(module.name,name)for name in names}

    def namespace_names(self):
        from .native_module_annotations import possible as annotation_presence
        bound={binding.name for binding in self.unit.iter_bindings(executable_only=True)
               if self.model.module_owner(binding.owner)and binding.role not in {'load','parameter'}}
        initial=set().union(*(self.namespace_initial_names(module)for module in self.modules.values()))
        main=self.modules[self.unit.main.name]
        bound.update(self.unit.global_name(main.name,name)for name in annotation_presence(self.model,main))
        # Initialization depends on the actual module generation, not the
        # statically shared layout; its own initial bits are set by the factory.
        exports={name for name in self.model.namespace.incoming if isinstance(name,QualifiedName)and not getattr(name,"_native_class_namespace_field",False)}
        return sorted(initial|bound|exports|set(self.implicit_values)|set(self.implicit_members)),frozenset()



def writes_module_name(unit):
    return any(binding.name=='__name__' and unit.is_module_scope(binding.owner)
               and binding.role not in {'load','parameter'} for binding in unit.bindings)


def names_rebound(model):
    if not hasattr(model,'rebound_module_names'):
        units=getattr(model.unit,'executable_source_units',())
        model.rebound_module_names=frozenset(unit.name for unit in units if writes_module_name(unit))
    return model.rebound_module_names


def needs_linking(program,*,integer="i64",scalar_stdout=False):
    native_adapters=native_adapter_module_names(program)
    from .native_module_spec import uses_spec
    if any(uses_spec(unit) for unit in program.units):return True
    from .native_function_defaults import uses_defaults
    if any(uses_defaults(unit) for unit in program.units if unit.name not in native_adapters):return True
    if any(writes_module_name(unit) for unit in program.units):return True
    if any(binding.name=='__package__' and unit.is_module_scope(binding.owner)
           and binding.role not in {'load','parameter'}
           for unit in program.units for binding in unit.bindings):return True
    from .native_star_imports import is_star
    from .native_source_decorators import module_scope
    if any(is_star(node)for unit in program.units for node in ast.walk(unit.tree)):return True
    if any(isinstance(node, ast.FunctionDef) and node.decorator_list and module_scope(unit, node)
           for unit in program.units for node in ast.walk(unit.tree)):return True
    if any(item.origin == 'missing' for unit in program.units for item in unit.imports):return True
    # exec(<literal>) code shares the module namespace of the linked path.
    if getattr(program,'exec_units',()):return True
    from .module_catalog import VENDORED_MODULES
    from .native_module_capabilities import needs_linked_members
    from .native_class_namespaces import requires_namespaces
    # Builtin exports are snapshots of the same canonical namespace as its
    # module-object imports; source modules retain their own global shadows.
    builtin_namespace=any(module.name=='builtins'and module.origin=='builtin'for module in program.modules)
    from .native_function_instances import module_loop_definitions
    if any(next(module_loop_definitions(statement),None) is not None
           for unit in program.units if unit.name not in native_adapters for statement in unit.tree.body):return True
    reached_with=any(isinstance(node,ast.With)for unit in program.units if unit.name not in native_adapters for node in ast.walk(unit.tree))
    from .native_exit import requires_linking as exit_requires_linking
    from .native_type_objects import requires_linking as type_requires_linking
    return type_requires_linking(program)or reached_with or requires_namespaces(program)or needs_linked_members(program,integer=integer,scalar_stdout=scalar_stdout)or builtin_namespace or exit_requires_linking(program)or any(module.origin in {'main','user','namespace'}or module.origin=='vendored'and module.name not in VENDORED_MODULES
               for module in program.modules)



def generate_linked(program,integer,*,prune_output=True,diagnostic_out=None,string_mode='ascii'):
    from .native_linked_frames import generate_linked as generate
    return generate(program,integer,prune_output=prune_output,diagnostic_out=diagnostic_out,string_mode=string_mode)


def _none_value(value):
    from .native_classes import shape
    from .native_types import alternatives
    choices=alternatives(shape(value))
    return bool(choices)and all(choice=='none'for choice in choices)


def _streams_unused(unit):
    """No code reads a standard stream object or uses print/input.

    Replacing sys.stdin or sys.stdout with None is then unobservable: nothing
    reads, writes or flushes the replaced objects, and the interpreter's own
    exit-time flush finds no pending output. Raw descriptor I/O such as
    os.read and os.write does not go through these objects.
    """
    for source in getattr(unit,'source_units',None)or(unit,):
        for node in ast.walk(source.tree):
            if isinstance(node,ast.Name)and node.id in {'print','input','help','breakpoint'}:return False
            if isinstance(node,ast.Attribute)and node.attr in {'stdin','stdout','stderr','__stdin__','__stdout__'}and isinstance(node.ctx,ast.Load):return False
            if isinstance(node,ast.ImportFrom)and node.module=='sys'and any(alias.name in {'stdin','stdout','stderr','__stdin__','__stdout__','*'}for alias in node.names):return False
    return True


def _always_bound(module,name):
    """Whether a completed import of ``module`` always binds ``name``, so module __getattr__ is never consulted.

    The module body binds it with an unconditional top-level statement, nothing
    deletes it or edits the namespace dynamically, and the module imports no
    other source module (no import cycle can read it before that statement).
    """
    import sys
    source=getattr(module,'source_unit',None)
    if source is None or getattr(source,'tree',None)is None:return False
    tree=source.tree
    def binds(statement):
        if isinstance(statement,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):return statement.name==name
        if isinstance(statement,ast.Assign):return any(isinstance(target,ast.Name)and target.id==name for target in statement.targets)
        if isinstance(statement,ast.AnnAssign):return statement.value is not None and isinstance(statement.target,ast.Name)and statement.target.id==name
        return False
    if not any(binds(statement)for statement in tree.body):return False
    for node in ast.walk(tree):
        if isinstance(node,ast.Delete)and any(isinstance(target,ast.Name)and target.id==name for target in node.targets):return False
        if isinstance(node,ast.Name)and node.id in {'globals','vars','locals','exec','eval','__import__'}:return False
        if isinstance(node,ast.Attribute)and node.attr in {'__dict__','modules'}:return False
        if isinstance(node,ast.Import)and any(alias.name.split('.')[0]not in sys.stdlib_module_names for alias in node.names):return False
        if isinstance(node,ast.ImportFrom)and(node.level or(node.module or'').split('.')[0]not in sys.stdlib_module_names):return False
    return True
