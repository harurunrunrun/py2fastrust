"""Per-execution function data, separate from its captured environment."""
import ast


def module_loop_definitions(statement, repeated=False):
    if isinstance(statement,ast.FunctionDef):
        if repeated:yield statement
        return
    if isinstance(statement,(ast.ClassDef,ast.AsyncFunctionDef)):return
    repeated=repeated or isinstance(statement,(ast.For,ast.While))
    for child in ast.iter_child_nodes(statement):
        if isinstance(child,(ast.stmt,ast.ExceptHandler,ast.match_case)):
            yield from module_loop_definitions(child,repeated)


def module_instanced(model,node):
    definitions=getattr(model,'repeated_module_definitions',())
    return bool(definitions) and model.unit.ordinal(node) in definitions


def instanced(lexical,plan):
    return lexical.definition(plan)in lexical.repeated_definitions or module_instanced(lexical.model,plan.node)


def data_type(lexical,plan):return 'ClassFunctionData'+str(lexical.definition(plan))


def reference_type(lexical,plan):return 'ClassFunctionInstanceRef'+str(lexical.definition(plan))


def reference(lexical,emitter,plan,owner):
    definition=lexical.definition(plan)
    data='('+owner+').instance_'+str(definition)+'.borrow().clone().expect("function data initialized before binding")'
    return reference_type(lexical,plan)+'{environment:('+owner+').clone(),data:'+data+'}'


def emit_define(lexical,emitter,plan,owner,environment):
    from .native_classes import shape
    lines=[];fields=[];stores=[]
    for index,(name,expression)in enumerate(plan.defaults.items()):
        if name in plan.default_literals:continue
        if (plan.index,name) in lexical.relative_defaults:
            lines.append('let _='+emitter.expression(expression).code+';')
            continue
        before,value=emitter.capture(emitter.expression(expression));lines.append(before)
        encoded=emitter.coerce(value,shape(plan.default_cells[name]),expression)
        temporary=emitter.fresh();lines.append('let '+temporary+'='+encoded+';')
        fields.append('default_'+str(index)+':'+temporary)
        slot=sorted(owner.defaults).index((plan.index,name))
        stores.append('('+environment+').default_'+str(slot)+'.replace(Some('+temporary+'.clone()));')
    definition=lexical.definition(plan)
    data='std::rc::Rc::new('+data_type(lexical,plan)+'{'+','.join(fields)+'})'
    # All defaults finish before replacing the previous successful binding.
    lines+=stores
    lines.append('('+environment+').instance_'+str(definition)+'.replace(Some('+data+'));')
    lines.append('('+environment+').defined_'+str(definition)+'.set(true);')
    return ''.join(lines)


def emit_module_instance(emitter,plan):
    from .native_classes import shape
    lexical=emitter.model.lexical
    lines=[]
    fields=[]
    for index,(name,expression) in enumerate(plan.defaults.items()):
        if name in plan.default_literals:continue
        before,value=emitter.capture(emitter.expression(expression))
        lines.append(before)
        captured=emitter.fresh()
        lines.append('let '+captured+'='+emitter.coerce(value,shape(plan.default_cells[name]),expression)+';')
        fields.append('default_'+str(index)+':'+captured)
    data='Rc::new('+data_type(lexical,plan)+'{'+','.join(fields)+'})'
    return '{'+''.join(lines)+reference_type(lexical,plan)+'{data:'+data+'}}'


def _live_instances(lexical):
    model=lexical.model
    definitions=lexical.repeated_definitions|set(getattr(model,'repeated_module_definitions',()))
    for definition in sorted(definitions):
        plan=lexical.plans[definition]
        parent=lexical.parent_scope(plan)
        owner=lexical.environments[parent].plan if parent else model.module_plans[plan.module_name]
        if owner.reachable:yield definition,plan,parent


def _stored_defaults(lexical,plan,parent):
    if parent is None and not plan.reachable:
        model=lexical.model
        reached=model.reached_statements
        owner=model.module_plans[plan.module_name]
        if reached is not None and (owner.index,id(plan.node)) not in reached:return
    for index,(name,expression)in enumerate(plan.defaults.items()):
        if name not in plan.default_literals and (plan.index,name) not in lexical.relative_defaults:
            yield index,expression,plan.default_cells[name]


def runtime(lexical,emitter):
    from .native_classes import shape
    lines=[]
    for _,plan,parent in _live_instances(lexical):
        fields=['default_'+str(index)+':'+emitter.rust_type(shape(value))
                for index,_,value in _stored_defaults(lexical,plan,parent)]
        data=data_type(lexical,plan)
        lines.append('struct '+data+'{'+','.join(fields)+'}')
        environment='environment:std::rc::Rc<'+lexical.environment_type(parent)+'>,'if parent else''
        lines.append('#[derive(Clone)]struct '+reference_type(lexical,plan)+'{'+environment+'data:std::rc::Rc<'+data+'>}')
    return '\n'.join(lines)


def lifetime_edges(lexical,edges,targets):
    from .native_classes import shape
    for definition,plan,parent in _live_instances(lexical):
        cells=tuple(_stored_defaults(lexical,plan,parent))
        if parent is None:
            for _,expression,value in cells:lexical.model.storage(value,expression)
        node=('function_defaults',definition)
        edges[node]={target for _,_,value in cells for target in targets(shape(value))}
        if parent:edges.setdefault(('environment',parent),set()).add(node)
