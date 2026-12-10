"""Original literal attribute operations over linked module namespaces."""
import ast


def _modules(model,node,receiver,name,*,deleting=False):
    from .native_classes import ClassUnsupported
    from .native_module_linking import ModuleType
    choices=model.module_linker.module_receiver_kinds(receiver,name)
    if not choices:return ()
    if name.startswith('__') and name.endswith('__'):
        raise ClassUnsupported(node,'module attribute metadata needs its particular descriptor protocol',
                               proof='ordinary source-module namespace member')
    for choice in choices:
        if not isinstance(choice,ModuleType):continue
        module=model.module_linker.by_number[choice.number]
        if module.source_unit is None or module.native_adapter:
            raise ClassUnsupported(node,'this module has no linked source namespace supporting attribute presence and deletion',
                                   proof='linked source-module namespace identity')
        hook=model.unit.global_name(module.name,'__getattr__')
        if not deleting and hook in model.namespace.incoming:
            raise ClassUnsupported(node,'hasattr on this module needs its source __getattr__ fallback',
                                   proof='closed module attribute lookup')
    return choices


def argv_getattr(node):
    return (isinstance(node,ast.Call)and isinstance(node.func,ast.Name)and node.func.id=='getattr'
            and len(node.args)in {2,3}and not node.keywords
            and all(not isinstance(argument,ast.Starred)for argument in node.args)
            and isinstance(node.args[1],ast.Constant)and node.args[1].value=='argv')


def analyze_argv_getattr(model,plan,node,environment):
    from .native_classes import ClassUnsupported,shape
    from .native_types import alternatives
    from .references import BuiltinIdentity

    if not argv_getattr(node):return None
    sites=model.__dict__.setdefault('native_argv_getattr_calls',set())
    key=plan.index,id(node)
    sites.discard(key)
    if model.builtin_identity(plan,node.func,environment)!=BuiltinIdentity('getattr'):
        return None
    receiver=model.expression(plan,node.args[0],environment)
    owner=shape(receiver)
    if owner is None and not model.final:return model.cell(plan,node)
    linker=model.module_linker
    choices=alternatives(owner)
    sys_module=linker.modules.get('sys')
    if sys_module is None or not sys_module.native_adapter or sys_module.kind not in choices:
        from .native_instance_attributes import analyze
        return analyze(model,plan,node,environment,receiver=receiver)
    if any(kind!='none'and kind!=sys_module.kind for kind in choices):
        raise ClassUnsupported(node,'getattr for argv mixes the canonical sys module with a receiver that needs another attribute lookup protocol',
                               types=(('receiver',owner),),proof='canonical sys.argv attribute identity')
    default=model.expression(plan,node.args[2],environment)if len(node.args)==3 else None
    value=linker.export_cell(sys_module.kind,'argv',node,context=(plan,environment))
    sites.add(key)
    if 'none'not in choices or default is None:
        return model.remember(plan,node,value)
    result=model.cell(plan,node)
    for candidate in (value,default):
        if not model.namespace.contribute(result,candidate,node,force=True):model.contribute(result,candidate,node)
    return result


def emit_argv_getattr(emitter,node):
    from .native import _string
    from .native_classes import Expression
    from .native_unions import project

    if (emitter.plan.index,id(node))not in getattr(emitter.model,'native_argv_getattr_calls',()):return None
    before,owner=emitter.capture(emitter.expression(node.args[0]))
    default=None
    if len(node.args)==3:
        setup,default=emitter.capture(emitter.expression(node.args[2]))
        before+=setup
    wanted=emitter.kind(node)

    def read(kind,code):
        if kind=='none':
            if default is not None:return emitter.coerce(default,wanted,node)
            message=_string("AttributeError: 'NoneType' object has no attribute 'argv'")
            return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+message+'.to_owned())',node)
        value=emitter.export(Expression(code,kind),kind,'argv',node)
        found=emitter.coerce(value,wanted,node)
        if default is None:return found
        result=emitter.fresh()
        # Keep the unused default alive until the attribute has been read.
        return '{let '+result+'='+found+';let _='+default.code+';'+result+'}'


    return Expression('{'+before+project(owner.kind,owner.code,read)+'}',wanted)


def analyze_hasattr(model,plan,node,environment):
    from .native_classes import shape
    from .references import BuiltinIdentity
    if not isinstance(node.func,ast.Name) or model.builtin_identity(plan,node.func,environment)!=BuiltinIdentity('hasattr'):
        return None
    if len(node.args)!=2 or node.keywords or not isinstance(node.args[1],ast.Constant) or type(node.args[1].value) is not str:
        return None
    value=model.expression(plan,node.args[0],environment)
    receiver=shape(value)
    if receiver is None and not model.final:return model.cell(plan,node)
    name=node.args[1].value
    if not _modules(model,node,receiver,name):
        from .native_instance_attributes import analyze
        return analyze(model,plan,node,environment,receiver=value)
    model.namespace.globals_observed=True
    model.__dict__.setdefault('native_module_hasattr',set()).add((plan.index,id(node)))
    return model.cell(plan,node,'bool')


def emit_hasattr(emitter,node):
    from .native_classes import Expression
    from .native_globals_view import names
    from .native_unions import project
    model=emitter.model
    if (emitter.plan.index,id(node)) not in getattr(model,'native_module_hasattr',()):return None
    before,owner=emitter.capture(emitter.expression(node.args[0]))
    all_names=names(model.namespace)[0]
    def branch(kind,code):
        if kind=='none':return 'false'
        module=model.module_linker.by_number[kind.number]
        key=model.unit.global_name(module.name,node.args[1].value)
        if key not in all_names:return 'false'
        present=emitter.fresh()
        return f'{{let {present}=({code}).borrow().present[{all_names.index(key)}];{present}}}'
    return Expression('{'+before+project(owner.kind,owner.code,branch)+'}','bool')


def analyze_delete(model,target,receiver):
    if not hasattr(model,'module_linker'):return False
    choices=_modules(model,target,receiver,target.attr,deleting=True)
    if not choices:return False
    model.namespace.globals_observed=True
    for kind in choices:
        if kind=='none':continue
        module=model.module_linker.by_number[kind.number]
        key=model.unit.global_name(module.name,target.attr)
        if key in model.namespace.incoming:
            model.namespace.active.add(key)
            model.namespace.refresh(key,target)
    return True


def emit_delete(emitter,target,setup,reference):
    from .native import _string
    from .native_globals_view import names
    from .native_unions import project
    _,owner,name=reference
    model=emitter.model
    namespace=model.namespace
    all_names=names(namespace)[0]
    def branch(kind,code):
        if kind=='none':return emitter.missing_module_attribute(target,'none')
        module=model.module_linker.by_number[kind.number]
        key=model.unit.global_name(module.name,name)
        message=_string(f"AttributeError: 'module' object has no attribute '{name}'")
        if key not in all_names:return emitter.at(f'Err::<(),String>({message}.to_owned())',target)
        index=all_names.index(key)
        values=emitter.fresh()
        payload=(f'{values}.value_{namespace.index(key)}.take()' if key in namespace.active else '()')
        removed=emitter.fresh()
        delete=(f'{{let {removed}={{let mut {values}=({code}).borrow_mut();'
                f'if !{values}.present[{index}]{{Err({message}.to_owned())}}else{{'
                f'{values}.present[{index}]=false;Ok({payload})}}}};{removed}.map(drop)}}')
        return emitter.at(delete,target)
    return setup+project(owner.kind,owner.code,branch)+';'
