"""A typed live view of actual module binding presence, separate from fallback."""
import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class GlobalsViewType:
    _native_kind_tag="module_globals_dict"
    _native_namespace_view=True
    _native_reference_cloneable=True


GLOBALS_VIEW=GlobalsViewType()


def names(namespace):
    model=namespace.model
    linker=getattr(model,'module_linker',None)
    if linker is not None:return linker.namespace_names()
    from .native_module_annotations import possible as annotation_presence
    initial={"__name__","__doc__","__package__","__loader__","__spec__","__builtins__"}
    initial.update(annotation_presence(model))
    if not(model.filename.startswith("<")and model.filename.endswith(">")):
        initial.update({"__file__","__cached__"})
    bound={binding.name for binding in model.unit.bindings
           if model.module_owner(binding.owner)and binding.role not in {"load","parameter"}}
    return sorted(initial|bound),initial


def store(emitter,node,*,name=None,present=True):
    namespace=emitter.model.namespace
    if not namespace.globals_observed:return ""
    if name is None:
        binding=namespace.owners.get(emitter.model.unit.ordinal(node))
        if binding is None or not emitter.model.module_owner(binding.owner):return ""
        name=binding.name
    all_names,_=names(namespace)
    if name not in all_names:return ""
    index=all_names.index(name)
    return f"class_scope.globals.borrow_mut().present[{index}]={str(present).lower()};"


def imported(emitter,node):
    if not emitter.model.namespace.globals_observed:return ""
    result=[]
    for value in ast.walk(node):
        binding=emitter.model.namespace.owners.get(emitter.model.unit.ordinal(value))
        if binding is not None and emitter.model.module_owner(binding.owner)and binding.role=="import":
            result.append(store(emitter,value))
    return ''.join(result)


def runtime(namespace):
    from .native import _string
    if not namespace.globals_observed:return ""
    all_names,_=names(namespace)
    linker=getattr(namespace.model,'module_linker',None)
    if linker is None:
        arms=','.join(f'{_string(name)}=>view.0.borrow().present[{index}]'for index,name in enumerate(all_names))
        contains='match key.as_str(){'+arms+',_=>false}'
    else:
        modules=[]
        for module in linker.modules.values():
            choices=[(index,name)for index,name in enumerate(all_names)if name.module_name==module.name]
            arms=','.join(f'{_string(name.python_name)}=>values.present[{index}]'for index,name in choices)
            modules.append(f'{module.number}=>match key.as_str(){{{arms},_=>false}}')
        contains='let values=view.0.borrow();match values.class_module_id{'+','.join(modules)+',_=>false}'
    return ('#[derive(Clone)]\nstruct ClassGlobalsView(Rc<RefCell<ClassGlobals>>);\n'
            'fn class_globals_contains(view:&ClassGlobalsView,key:&NativeText)->bool{'
            +contains+'}\n'
            'fn class_globals_length(view:&ClassGlobalsView)->usize{'
            'view.0.borrow().present.iter().filter(|value|**value).count()}\n')


def comparison(emitter,operator,left,right,node):
    from .native_classes import Expression,ClassUnsupported,domain
    a,b=domain(left.kind),domain(right.kind)
    if a==b=="globals_dict"and isinstance(operator,(ast.Is,ast.IsNot,ast.Eq,ast.NotEq)):
        test=f"Rc::ptr_eq(&{left.code}.0,&{right.code}.0)"
        return f"!({test})"if isinstance(operator,(ast.IsNot,ast.NotEq))else test
    if b!="globals_dict"or not isinstance(operator,(ast.In,ast.NotIn)):return None
    if a=="str":code=f"class_globals_contains(&{right.code},&{left.code})"
    elif a in {"int","int_bool","bool","float","none","bytes","range","function","object"}:code="false"
    elif a in {"list","globals_dict"}:
        name="list"if a=="list"else"dict"
        code=emitter.at(f'Err::<bool,String>("TypeError: cannot use \'{name}\' as a dict key (unhashable type: \'{name}\')".to_owned())',node)
    else:
        raise ClassUnsupported(node,"this globals-dictionary key needs Python hash/equality protocol dispatch; only primitive, function and default-object keys are implemented",types=(("key",left.kind),),proof="dictionary key hashability and equality")
    return f"!({code})"if isinstance(operator,ast.NotIn)else code


def analyze_subscript(model,plan,node,owner,environment):
    from .native_classes import ClassUnsupported
    from .native_types import EMPTY

    if owner.tag!='globals_dict':
        return None
    namespace=model.namespace
    if (getattr(model,'module_linker',None) is not None or
            not isinstance(node.slice,ast.Constant) or type(node.slice.value) is not str):
        raise ClassUnsupported(node, 'globals() indexed lookup needs a literal string key and one known module namespace',
                               proof='typed module namespace value lookup')
    name=node.slice.value
    known,initial=names(namespace)
    if (name in initial or name in namespace.implicit_names or name=='__annotate__' or
            name in known and not namespace.eligible(name)):
        raise ClassUnsupported(node,'this module namespace member has presence metadata but no typed value slot',
                               proof='typed module namespace value lookup')
    model.exceptions.require(node)
    if name not in known:
        return model.cell(plan,node,EMPTY)
    namespace.active.add(name)
    schema=namespace.refresh(name,node)
    value=environment.get(name,schema) if model.is_module_plan(plan) else schema
    return model.remember(plan,node,value)


def emit_subscript(emitter,node,owner,index,wanted):
    from .native_classes import Expression,domain
    from .native_class_globals import narrow_binding
    from .native_types import EmptyType

    if domain(owner.kind)!='globals_dict':
        return None
    name=node.slice.value
    error='format!("KeyError: {}",'+emitter.show(index,node,True)+')'
    if isinstance(wanted,EmptyType):
        code=emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+error+')',node)
        return Expression(code,wanted)
    namespace=emitter.model.namespace
    slot=namespace.index(name)
    value=emitter.fresh()
    lookup=(f'{{let {value}=({owner.code}).0.borrow().value_{slot}.clone();'
            f'{value}.ok_or_else(||{error})}}')
    code=emitter.at(lookup,node)
    return narrow_binding(emitter,node,dict(namespace.fields())[name],wanted,code)
