"""Typed lexical environments for compiled nested functions.

Definition and binding identities come from SourceUnit, never a module-name
lookup. A lexical environment belongs to an invocation of its owning frame;
its schema is shared by all such invocations, its values are not.
"""
import ast
from dataclasses import dataclass,field


@dataclass
class EnvironmentShape:
    scope: int
    plan: object
    parent: int
    fields: dict=field(default_factory=dict)
    functions: dict=field(default_factory=dict)
    defaults: dict=field(default_factory=dict)


def requires_environments(unit,analysis,targets):
    """Nested executable FunctionDefs require closure conversion up front."""
    owners={binding.node:binding.owner for binding in unit.bindings if binding.role=='definition'}
    nodes={unit.ordinal(node):node for node in ast.walk(unit.tree)}
    entered={definition for definition,kinds in analysis.scopes if definition is not None}
    entered.update(definition for definitions in targets.values()for definition in definitions)
    scopes={unit.scope_for(nodes[definition]).ordinal for definition in entered}
    return any(isinstance(node,ast.FunctionDef)and owners.get(unit.ordinal(node),0)in scopes
               and unit.scopes[owners[unit.ordinal(node)]].kind=='function'
               for node in nodes.values())


def own_return_values(unit,node):
    """Nested returns do not determine an enclosing function's result ABI."""
    if isinstance(node,ast.GeneratorExp):
        yield node.elt
        return
    if unit is None:
        if isinstance(node,ast.Lambda):
            yield node.body
            return
        pending=list(node.body)
        while pending:
            value=pending.pop()
            if isinstance(value,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):continue
            if isinstance(value,ast.Return):yield value.value
            pending.extend(child for child in ast.iter_child_nodes(value)if isinstance(child,ast.stmt))
        return
    if isinstance(node,ast.Lambda):
        yield node.body
        return
    scope=unit.scope_for(node).ordinal
    for value in ast.walk(node):
        if isinstance(value,ast.Return)and unit.nodes[unit.ordinal(value)].scope==scope:yield value.value


class LexicalCells:
    def __init__(self,model):
        from .native_classes import Cell
        self.model=model
        self.unit=model.unit
        self.bindings={binding.node:binding for binding in model.iter_bindings()}
        self.plans={}
        self.scope_plans={self.scope(plan):plan for plan in model.plans if model.is_module_plan(plan)}
        self.parents={scope:None for scope in self.scope_plans}
        self.definitions={}
        self.versioned={}
        self.environments={}
        self.definition_cells={}
        self.boundary_writes=set()
        self.repeated_definitions=set()
        self.relative_defaults={}
        self.active=set()
        self.Cell=Cell
        if self.unit is not None:self.discover()

    def definition(self,plan):return self.unit.ordinal(plan.node)

    def scope(self,plan):
        if self.model.is_module_plan(plan):
            return self.unit.module_roots[plan.module_name]if hasattr(self.unit,"module_roots")else 0
        return self.unit.scope_for(plan.node).ordinal

    def iter_nodes(self):
        return self.model.iter_nodes()

    def execution_scope(self,scope):
        while scope is not None and self.unit.scopes[scope].kind=='comprehension':scope=self.unit.scopes[scope].parent
        return scope

    def discover(self):
        from .native_classes import ClassUnsupported
        # Existing module functions and class methods keep their registered
        # plans. Nested functions extend the canonical definition registry.
        for plan in self.model.plans[1:]:
            if not isinstance(plan.node,ast.FunctionDef):continue
            self.plans[self.definition(plan)]=plan
            self.scope_plans[self.scope(plan)]=plan
            binding=self.bindings[self.definition(plan)]
            owner=binding.owner
            while self.unit.scopes[owner].kind=="class":owner=self.unit.scopes[owner].parent
            self.parents[self.scope(plan)]=owner
        nodes={self.unit.ordinal(node):node for node in self.model.iter_nodes()}
        ast_parents={id(child):parent for parent in self.model.iter_nodes()for child in ast.iter_child_nodes(parent)}
        pending=[(ordinal,node)for ordinal,node in nodes.items()
                 if isinstance(node,(ast.FunctionDef,ast.Lambda))and ordinal not in self.plans
                 and id(node)in self.unit.function_signatures]
        while pending:
            remaining=[]
            for ordinal,node in pending:
                binding=self.bindings.get(ordinal)
                owner=binding.owner if binding else self.unit.nodes[ordinal].scope
                if isinstance(node,ast.Lambda):
                    if not self.model.lambda_cells.register_scope(self,owner):
                        remaining.append((ordinal,node));continue
                    self.model.lambda_cells.register(self,ordinal,node,owner)
                    continue
                if self.unit.scopes[owner].kind!='function':
                    raise ClassUnsupported(node,'this function definition belongs to an unimplemented class/dynamic namespace',proof='canonical lexical callable ownership')
                if owner not in self.scope_plans:remaining.append((ordinal,node));continue
                plan=self.model.function(node)
                self.plans[ordinal]=plan
                self.scope_plans[self.scope(plan)]=plan
                self.parents[self.scope(plan)]=owner
            if len(remaining)==len(pending):
                raise ClassUnsupported(remaining[0][1],'the enclosing lexical function has no compiled frame plan',proof='lexical frame ancestry')
            pending=remaining
        for definition,plan in self.plans.items():
            if isinstance(plan.node,ast.Lambda):continue
            binding=self.bindings[definition]
            owner=binding.owner
            if self.unit.scopes[owner].kind=='class':
                while not self.model.module_owner(owner):owner=self.unit.scopes[owner].parent
            self.parents[self.scope(plan)]=owner
            if self.model.module_owner(owner):continue
            key=owner,binding.name
            if key in self.definitions:
                first=self.definitions[key]
                self.versioned.setdefault(key,(self.definition(first),self.Cell()))
                self.model.namespace.flow_cells.add(self.definition_cells[self.definition(first)])
            else:
                self.definitions[key]=plan
            parent=ast_parents.get(id(plan.node))
            while parent is not None and not isinstance(parent,(ast.FunctionDef,ast.ClassDef)):
                if isinstance(parent,(ast.For,ast.While,ast.AsyncFor)):self.repeated_definitions.add(definition)
                parent=ast_parents.get(id(parent))
            self.definition_cells[definition]=self.Cell('function',(definition,))
            if key in self.versioned:
                self.model.namespace.flow_cells.add(self.definition_cells[definition])
            environment=self.environment(owner)
            environment.functions[definition]=plan
            for name in plan.defaults:
                if name in plan.default_literals:continue
                environment.defaults[(plan.index,name)]=plan.default_cells[name]
                self.model.namespace.defaults.pop((plan.index,name),None)
        def enclosing_class_name(scope):
            parent=self.unit.scopes[scope].parent
            while parent is not None and self.unit.scopes[parent].kind=='comprehension':
                parent=self.unit.scopes[parent].parent
            namespaces=getattr(self.model,'class_namespaces',None)
            owner=None if namespaces is None else namespaces.scopes.get(parent)
            return None if owner is None else namespaces.qualname(owner)

        def generator_qualification(scope):
            owner=enclosing_class_name(scope)
            if owner is not None:return owner+'.<genexpr>'
            parent=self.parents[scope]
            while parent is not None and self.unit.scopes[parent].kind=='comprehension':parent=self.parents[parent]
            if parent is None or self.model.module_owner(parent):return '<genexpr>'
            if parent in self.model.lambda_cells.generator_scopes:
                return generator_qualification(parent)+'.<genexpr>'
            prefix=qualify(self.scope_plans[parent])
            separator='.<locals>.'if self.unit.scopes[parent].kind=='function'else'.'
            return prefix+separator+'<genexpr>'
        def qualify(plan):
            cached=getattr(plan,'qualified_name',None)
            if cached is not None:return cached
            parent=self.parents[self.scope(plan)]
            while parent is not None and self.unit.scopes[parent].kind=="comprehension":parent=self.parents[parent]
            name=getattr(plan.node,'name','<lambda>')
            if plan.owner is not None:result=plan.owner.node.name+'.'+name
            elif parent in self.model.lambda_cells.generator_scopes:result=generator_qualification(parent)+'.'+name
            elif (owner:=enclosing_class_name(self.scope(plan))) is not None:result=owner+'.'+name
            elif parent is not None and not self.model.module_owner(parent):result=qualify(self.scope_plans[parent])+'.<locals>.'+name
            else:result=name
            plan.qualified_name=result
            return result
        for plan in self.plans.values():qualify(plan)
        for binding in self.model.iter_bindings():
            key=binding.owner,binding.name
            if key in self.definitions and binding.role not in {'load','definition'}:
                self.boundary_writes.add(key)
            if self.model.module_owner(binding.owner)or self.unit.scopes[binding.owner].kind not in {'function','comprehension'}:continue
            if binding.owner not in self.scope_plans:continue
            if self.execution_scope(binding.scope)==binding.owner or key in self.definitions:continue
            environment=self.environment(binding.owner)
            environment.fields.setdefault(binding.name,self.Cell())
        self.select_relative_defaults()
        # An environment can access every enclosing environment through a
        # typed parent pointer. There is one pointer per lexical nesting edge.
        for environment in list(self.environments.values()):
            parent=environment.parent
            while parent is not None and not self.model.module_owner(parent):
                self.environment(parent)
                parent=self.environment(parent).parent

    def select_relative_defaults(self):
        """Keep same-environment sibling defaults relative to that environment."""
        for owner in self.environments.values():
            for key in tuple(owner.defaults):
                index,name=key
                expression=self.model.plans[index].defaults[name]
                if not isinstance(expression,ast.Name):continue
                binding=self.binding(expression)
                if binding is None or binding.owner!=owner.scope:continue
                if (binding.owner,binding.name) in self.versioned:continue
                sibling=self.definitions.get((binding.owner,binding.name))
                if sibling is None or (binding.owner,binding.name)in self.boundary_writes:continue
                if sibling.node.decorator_list or self.definition(sibling)in self.repeated_definitions:continue
                # The Name can only produce this particular function in the
                # same invocation. Keeping its parent pointer as an environment
                # field would create a self-edge.
                self.relative_defaults[key]=sibling
                del owner.defaults[key]

    def environment(self,scope):
        if scope not in self.environments:
            plan=self.scope_plans[scope]
            parent=self.parents.get(scope)
            if isinstance(plan.node,ast.Lambda)and self.scope(plan)==scope:parent=self.model.lambda_cells.capture_parent(plan,parent)
            if parent is not None and self.model.module_owner(parent):parent=None
            self.environments[scope]=EnvironmentShape(scope,plan,parent)
        return self.environments[scope]

    def binding(self,node):return self.bindings.get(self.unit.ordinal(node))

    def function_for(self,node):
        binding=self.binding(node)
        return None if binding is None else self.definitions.get((binding.owner,binding.name))

    def field_for(self,node):
        binding=self.binding(node)
        environment=self.environments.get(binding.owner)if binding else None
        if environment is None or binding.name not in environment.fields:return None
        return environment,binding.name,environment.fields[binding.name]

    def store(self,plan,node,value,environment):
        field=self.field_for(node)
        if field is None:return False
        owner,name,schema=field
        if not self.model.namespace.contribute(schema,value,node,force=True):
            # An empty captured container already has an allocation layout;
            # body effects must still be able to infer its element storage.
            self.model.contribute(schema,value,node)
        self.active.add(owner.scope)
        environment[name]=schema
        from .native_guard_flow import lexical_store
        point=lexical_store(self.model,plan,node,value,owner.scope,name)
        if point is not None:environment[name]=point
        environment.definite.add(name)
        self.model.canonical_local(plan,name,schema)
        self.model.remember(plan,node,schema)
        return True

    def read(self,plan,node,environment):
        field=self.field_for(node)
        if field is None:return None
        owner,name,schema=field
        self.active.add(owner.scope)
        from .native_guard_flow import lexical_point
        point=lexical_point(self.model,plan,node,environment,owner.scope,name)
        if point is not None:return point
        return schema

    def snapshot(self):
        from .native_classes import shape
        fields=tuple((scope,tuple((name,shape(cell))for name,cell in sorted(environment.fields.items())))
                     for scope,environment in sorted(self.environments.items()))
        versions=tuple((key,shape(value))for key,(_,value)in self.versioned.items())
        module_defaults=tuple((definition,tuple(shape(value)for value in self.plans[definition].default_cells.values()))
                              for definition in sorted(getattr(self.model,'repeated_module_definitions',())))
        return fields,versions,module_defaults

    def define(self,plan,node,environment):
        nested=self.plans.get(self.unit.ordinal(node))if isinstance(node,ast.FunctionDef)else None
        if nested is None or self.model.module_owner(self.parents[self.scope(nested)]):return False
        binding=self.binding(node)
        if binding.owner!=self.scope(plan):return False
        value=self.definition_cells[self.definition(nested)]
        version=self.versioned.get((binding.owner,binding.name))
        if version is not None:
            # Defaults see the previous binding until this definition succeeds.
            self.model.namespace.define(plan,node,environment)
            self.model.namespace.contribute(version[1],value,node,force=True)
        environment[binding.name]=value
        environment.definite.add(binding.name)
        self.active.add(binding.owner)
        if version is None:self.model.namespace.define(plan,node,environment)
        return True

    def function_value(self,plan,node,environment):
        target=self.function_for(node)
        if target is None:return None
        binding=self.binding(node)
        if(binding.owner,binding.name)in self.boundary_writes:
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(node,'this lexical callable binding also has non-definition writes; versioned callable/closure lifetime cells are required',proof='lexical callable versions and cycle-safe environment ownership')
        self.active.add(binding.owner)
        version=self.versioned.get((binding.owner,binding.name))
        if version is not None:
            if binding.owner==self.scope(plan) and binding.name in environment:
                return environment[binding.name]
            return version[1]
        return self.definition_cells[self.definition(target)]

    def seed_arguments(self,plan):
        shape=self.environments.get(self.scope(plan))
        if shape is None:return
        for name,value in plan.arguments.items():
            if name in shape.fields:
                if not self.model.namespace.contribute(shape.fields[name],value,plan.node,force=True):
                    self.model.contribute(shape.fields[name],value,plan.node)

    def default_uninhabited(self):
        for environment in self.environments.values():
            if not environment.plan.reachable:continue
            for cell in environment.fields.values():
                if cell.root().tag is None:cell.root().tag='int'

    def parent_scope(self,plan):
        parent=self.parents.get(self.scope(plan))
        if isinstance(plan.node,ast.Lambda):parent=self.model.lambda_cells.capture_parent(plan,parent)
        return None if parent is not None and self.model.module_owner(parent)else parent

    def expression_environment(self,emitter,scope):
        overrides=getattr(emitter,"comprehension_environments",{})
        if scope in overrides:return overrides[scope]
        own=self.scope(emitter.plan)
        if own==scope and own in self.environments:
            if getattr(emitter.plan,'source_generator',None)is not None:
                from .native_source_generator_environments import own_expression
                captured=own_expression(emitter,scope)
                if captured is not None:return captured
                from .native_classes import ClassUnsupported
                raise ClassUnsupported(emitter.plan.node,"a source generator's own captured local cells require an owned lexical environment persisted in its resumable frame; that frame field and its lifetime edges are not implemented",proof='owned source generator lexical environment across suspension')
            return 'class_lexical_environment'
        current=self.parent_scope(emitter.plan)
        code=getattr(emitter,'lexical_environment_override',None)or'class_lexical_parent'
        while current not in {scope,0,None}:
            code=f'({code}).parent.clone()'
            current=self.parents[current]
        if current!=scope:
            from .native_classes import ClassUnsupported
            raise ClassUnsupported(emitter.plan.node,'the requested lexical binding is not in this closure environment chain',proof='typed lexical environment ancestry')
        return code

    @staticmethod
    def environment_type(scope):return f'ClassLexicalEnvironment{scope}'

    def signature(self,plan):
        from .native_call_context_effects import unused_parent,borrowed_parent
        if unused_parent(self.model,plan):return ''
        parent=self.parent_scope(plan)
        from .native_lexical_capture_views import parent_type
        view=parent_type(self.model,plan)
        kind=view or f'std::rc::Rc<{self.environment_type(parent)}>'
        return ''if not parent else f',class_lexical_parent:'+('&'if borrowed_parent(self.model,plan)else'')+kind

    def error_message(self,emitter,node):
        binding=self.binding(node);name=binding.name
        if binding.owner==getattr(emitter,'logical_binding_scope',self.scope(emitter.plan)):
            return f"UnboundLocalError: cannot access local variable '{name}' where it is not associated with a value"
        return f"NameError: cannot access free variable '{name}' where it is not associated with a value in enclosing scope"

    def emit_read(self,emitter,node,wanted):
        from .native import _string
        from .native_classes import Expression,shape
        field=self.field_for(node)
        if field is None:return None
        environment,name,schema=field;index=sorted(environment.fields).index(name)
        from .native_lexical_capture_views import optional_read
        code=optional_read(emitter,environment.scope,name)
        if code is None:
            owner=self.expression_environment(emitter,environment.scope)
            code=f'class_lexical_get_{environment.scope}_{index}(&({owner}))'
        code+=f'.ok_or_else(||{_string(self.error_message(emitter,node))}.to_owned())'
        from .native_scalar_heap_constants import lexical_getter
        code=lexical_getter(emitter,node,shape(schema),code)
        value=Expression(emitter.at(code,node),shape(schema))
        if(emitter.plan.index,id(node))in getattr(self.model,'guarded_lexical_reads',()):
            from .native_class_globals import narrow_binding
            return narrow_binding(emitter,node,value.kind,wanted,value.code)
        return Expression(emitter.coerce(value,wanted,node),wanted)

    def emit_store(self,emitter,node,value):
        from .native_classes import shape
        field=self.field_for(node)
        if field is None:return None
        environment,name,schema=field;index=sorted(environment.fields).index(name)
        owner=self.expression_environment(emitter,environment.scope)
        return f'({owner}).value_{index}.replace(Some({emitter.coerce(value,shape(schema),node)}));'

    def emit_function(self,emitter,node,wanted):
        from .native import _string
        from .native_classes import Expression
        from .native_aot_callables import AotFunctionType
        target=self.function_for(node)
        if target is None:return None
        parent=self.parent_scope(target);definition=self.definition(target)
        owner=self.expression_environment(emitter,parent)
        binding=self.binding(node)
        version=self.versioned.get((binding.owner,binding.name))
        if version is not None:
            arms=[]
            for actual in wanted.targets:
                plan=self.plans[actual]
                reference=self.model.callable_cells.lexical_reference_code(emitter,plan,owner)
                value=emitter.coerce(Expression(reference,AotFunctionType((actual,))),wanted,node)
                arms.append(f'{actual}=>Ok({value}),')
            missing=_string(self.error_message(emitter,node))
            code=f'match ({owner}).function_version_{version[0]}.get(){{' + ''.join(arms) + f'_=>Err({missing}.to_owned())}}'
            return Expression(emitter.at(code,node),wanted)
        reference=self.model.callable_cells.lexical_reference_code(emitter,target,owner)
        code=f'if ({owner}).defined_{definition}.get(){{Ok({reference})}}else{{Err({_string(self.error_message(emitter,node))}.to_owned())}}'
        value=Expression(emitter.at(code,node),AotFunctionType((definition,)))
        return Expression(emitter.coerce(value,wanted,node),wanted)

    def emit_define(self,emitter,node):
        from .native_classes import shape
        plan=self.plans.get(self.unit.ordinal(node))if isinstance(node,ast.FunctionDef)else None
        if plan is None or not self.parent_scope(plan):return None
        owner=self.environment(self.parent_scope(plan));environment=self.expression_environment(emitter,owner.scope);code=[]
        binding=self.binding(node)
        version=self.versioned.get((binding.owner,binding.name))
        publish='' if version is None else f'({environment}).function_version_{version[0]}.set({self.definition(plan)});'
        from .native_function_instances import instanced,emit_define
        if instanced(self,plan):return emit_define(self,emitter,plan,owner,environment)+publish
        for name,expression in plan.defaults.items():
            if name in plan.default_literals:continue
            if (plan.index,name) in self.relative_defaults:
                code.append('let _='+emitter.expression(expression).code+';')
                continue
            before,value=emitter.capture(emitter.expression(expression));index=sorted(owner.defaults).index((plan.index,name))
            code.append(before+f'({environment}).default_{index}.replace(Some({emitter.coerce(value,shape(plan.default_cells[name]),expression)}));')
        code.append(f'({environment}).defined_{self.definition(plan)}.set(true);')
        return ''.join(code)+publish

    def default_read(self,emitter,plan,name):
        from .native_classes import Expression,shape
        parent=self.parent_scope(plan)
        sibling=self.relative_defaults.get((plan.index,name))
        if sibling is not None:
            from .native_aot_callables import AotFunctionType
            # Dispatch supplies the original callee's environment, even after
            # the defining invocation has returned.
            environment=getattr(emitter,'lexical_environment_override',None)
            if environment is None:environment=self.expression_environment(emitter,parent)
            reference=self.model.callable_cells.lexical_reference_code(emitter,sibling,environment)
            original=Expression(reference,AotFunctionType((self.definition(sibling),)))
            wanted=shape(plan.default_cells[name])
            return Expression(emitter.coerce(original,wanted,plan.defaults[name]),wanted)
        instance=getattr(emitter,'function_instance_override',None)
        if instance is not None:
            index=list(plan.defaults).index(name)
            return Expression('('+instance+').default_'+str(index)+'.clone()',shape(plan.default_cells[name]))
        if not parent:return None
        owner=self.environments[parent];index=sorted(owner.defaults).index((plan.index,name))
        # During indirect dispatch this must be the captured callee's owner,
        # not an environment belonging to another invocation of the caller.
        environment=getattr(emitter,'lexical_environment_override',None)
        if environment is None:environment=self.expression_environment(emitter,parent)
        code=f'class_lexical_default_{parent}_{index}(&({environment}))'
        return Expression(code,shape(plan.default_cells[name]))

    def initialize(self,emitter):
        from .native_classes import Expression,shape
        scope=self.scope(emitter.plan);environment=self.environments.get(scope)
        if environment is None:return ''
        parent=''if not environment.parent else 'class_lexical_parent.clone()'
        code=f'let class_lexical_environment=std::rc::Rc::new({self.environment_type(scope)}::new({parent}));'
        for index,name in enumerate(emitter.plan.runtime_parameters):
            if name not in environment.fields:continue
            argument=Expression(f'class_argument_{index}',shape(emitter.plan.arguments[name]));slot=sorted(environment.fields).index(name)
            code+=f'class_lexical_environment.value_{slot}.replace(Some({emitter.coerce(argument,shape(environment.fields[name]),emitter.plan.node)}));'
        return code

    def delete(self,plan,node,environment):
        field=self.field_for(node)
        if field is None:return False
        owner,name,schema=field;self.active.add(owner.scope)
        environment[name]=schema;environment.definite.discard(name);self.model.remember(plan,node,schema)
        return True

    def emit_delete(self,emitter,node,*,checked=True):
        from .native import _string
        field=self.field_for(node)
        if field is None:return None
        owner,name,schema=field;environment=self.expression_environment(emitter,owner.scope);index=sorted(owner.fields).index(name)
        if not checked:return f'let _=({environment}).value_{index}.replace(None);'
        result=f'if ({environment}).value_{index}.borrow_mut().take().is_some(){{Ok(())}}else{{Err({_string(self.error_message(emitter,node))}.to_owned())}}'
        return emitter.at(result,node)+';'

    def runtime(self,emitter):
        from .native_classes import shape
        from .native_function_instances import instanced,data_type,runtime
        lines=[runtime(self,emitter)]
        for scope,environment in sorted(self.environments.items()):
            if not environment.plan.reachable:continue
            fields=[];initial=[];parameters=[]
            if environment.parent:
                parent=self.environment_type(environment.parent)
                fields.append(f'parent:std::rc::Rc<{parent}>');initial.append('parent');parameters.append(f'parent:std::rc::Rc<{parent}>')
            for index,(name,cell)in enumerate(sorted(environment.fields.items())):
                kind=emitter.rust_type(shape(cell))
                from .native_lexical_capture_views import shared
                cell_type=f'std::cell::RefCell<Option<{kind}>>';value='std::cell::RefCell::new(None)'
                if shared(self.model,scope,name):
                    cell_type='std::rc::Rc<'+cell_type+'>';value='std::rc::Rc::new('+value+')'
                fields.append(f'value_{index}:'+cell_type);initial.append(f'value_{index}:'+value)
                lines.append(f'fn class_lexical_get_{scope}_{index}(owner:&std::rc::Rc<{self.environment_type(scope)}>)->Option<{kind}>{{owner.value_{index}.borrow().clone()}}')
            for definition in sorted(environment.functions):
                fields.append(f'defined_{definition}:std::cell::Cell<bool>');initial.append(f'defined_{definition}:std::cell::Cell::new(false)')
                plan=environment.functions[definition]
                if instanced(self,plan):
                    fields.append(f'instance_{definition}:std::cell::RefCell<Option<std::rc::Rc<{data_type(self,plan)}>>>')
                    initial.append(f'instance_{definition}:std::cell::RefCell::new(None)')
            for (owner,_),(version,_) in self.versioned.items():
                if owner==scope:
                    fields.append(f'function_version_{version}:std::cell::Cell<usize>')
                    initial.append(f'function_version_{version}:std::cell::Cell::new(usize::MAX)')
            for index,((plan_index,name),cell)in enumerate(sorted(environment.defaults.items())):
                kind=emitter.rust_type(shape(cell));fields.append(f'default_{index}:std::cell::RefCell<Option<{kind}>>');initial.append(f'default_{index}:std::cell::RefCell::new(None)')
                lines.append(f'fn class_lexical_default_{scope}_{index}(owner:&std::rc::Rc<{self.environment_type(scope)}>)->{kind}{{owner.default_{index}.borrow().clone().expect("lexical default initialized before callable binding")}}')
            name=self.environment_type(scope);lines.append(f'struct {name}{{'+','.join(fields)+'}')
            lines.append(f'impl {name}{{fn new('+','.join(parameters)+')->Self{Self{'+','.join(initial)+'}}}')
        return '\n'.join(lines)

    def validate(self):
        """Reject unproved Rc cycles rather than retain every dead invocation."""
        from .native_classes import ClassUnsupported,InstanceType,shape
        from .native_types import ListType,TupleType,TupleSequenceType,NullableType,MaybeType,UnionType
        from .native_lexical_capture_views import prepare,shared,cell_node
        prepare(self)
        from .native_function_instances import instanced
        def targets(kind):
            from .native_module_linking import ClassReferenceType
            if isinstance(kind,ClassReferenceType)and hasattr(self.model,'properties'):
                yield('property_class_reference',kind.definition)
                return
            if getattr(kind,'_native_class_deque',False):yield('deque',kind.index)
            elif getattr(kind,'_native_mapping_view',False):yield('mapping_view',kind.index)
            elif getattr(kind,'_native_class_iterator',False):yield('iterator',kind.index)
            elif getattr(kind,'_native_class_mapping',False):yield('mapping',kind.index)
            elif hasattr(kind,'_native_singledispatch_owner'):yield('singledispatch',kind._native_singledispatch_owner.index)
            elif getattr(kind,'_native_function_reference',False):
                for definition in kind.definitions:
                    target=self.plans[definition]
                    if isinstance(target.node,ast.Lambda):yield("lambda",definition)
                    else:
                        parent=self.parent_scope(target)
                        if parent:yield("environment",parent)
                        if instanced(self,target):yield('function_defaults',definition)
                for owned in getattr(kind,'_native_owned_kinds',()):yield from targets(owned)
            elif isinstance(kind,InstanceType):yield('object',kind.name)
            elif isinstance(kind,(NullableType,MaybeType)):yield from targets(kind.value)
            elif isinstance(kind,(ListType,TupleSequenceType)):yield from targets(kind.element)
            elif isinstance(kind,TupleType):
                for field in kind.fields:yield from targets(field)
            elif isinstance(kind,UnionType):
                for branch in kind.alternatives:yield from targets(branch)
            elif getattr(kind,'_native_stored_reference',False):
                for owned in getattr(kind,'_native_owned_kinds',()):yield from targets(owned)
        edges={}
        for scope,environment in self.environments.items():
            if not environment.plan.reachable:continue
            node=('environment',scope);edges[node]=set()
            if environment.parent:edges[node].add(('environment',environment.parent))
            for name,cell in environment.fields.items():
                self.model.storage(cell,environment.plan.node)
                if shared(self.model,scope,name):
                    binding=cell_node(scope,name);edges[node].add(binding)
                    edges[binding]=set(targets(shape(cell)))
                else:edges[node].update(targets(shape(cell)))
            for cell in environment.defaults.values():
                self.model.storage(cell,environment.plan.node)
                edges[node].update(targets(shape(cell)))
        for name,owner in self.model.classes.items():
            edges[('object',name)]={target for field in owner.fields.values()for target in targets(shape(field.cell))}
        self.model.lambda_cells.add_lifetime_edges(edges,targets)
        self.model.iterators.add_lifetime_edges(edges,targets)
        self.model.mappings.add_lifetime_edges(edges,targets)
        self.model.deques.add_lifetime_edges(edges,targets)
        from .native_singledispatch import lifetime_edges as singledispatch_edges
        singledispatch_edges(self.model,edges,targets)
        from .native_function_instances import lifetime_edges
        lifetime_edges(self,edges,targets)
        if hasattr(self.model,'properties'):self.model.properties.add_lifetime_edges(edges,targets)
        raw_edges=edges
        from .native_class_gc import lexical_projection
        edges=lexical_projection(self.model,edges)
        done=set();visiting=set()
        def visit(node):
            if node in visiting:
                owner=next(iter(self.environments.values()),None)
                raise ClassUnsupported(owner.plan.node if owner is not None else self.model.tree,'these captured object/function fields can form a reference cycle; cycle-aware closure lifetime collection is not implemented, so an invocation environment cannot safely be retained by Rc alone',proof='cycle-safe lexical environment ownership')
            if node in done:return
            visiting.add(node)
            for target in edges.get(node,()):visit(target)
            visiting.remove(node);done.add(node)
        for node in edges:visit(node)
        from .native_source_generator_cursor_ownership import capture
        capture(self.model,raw_edges)
