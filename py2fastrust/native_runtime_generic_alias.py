"""Runtime generic aliases with retained, closed builtin type arguments."""
import ast
from dataclasses import dataclass

from .native_types import TupleType, alternatives, kind_tag


ORIGINS = frozenset({'list', 'tuple', 'dict', 'set', 'frozenset', 'type'})
ELLIPSIS = 'generic_alias_ellipsis'


@dataclass(frozen=True)
class RuntimeGenericAlias:
    origin: str
    arguments: TupleType
    _native_runtime_generic_alias = True
    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_python_name = 'types.GenericAlias'
    _native_python_type_name = 'types.GenericAlias'

    @property
    def _native_kind_tag(self):
        return 'generic_alias_' + self.origin + '_' + kind_tag(self.arguments)


def builtin_classes(kind):
    from .native_aot_callables import function_kind
    from .native_type_objects import BuiltinClass, legacy_class

    if isinstance(kind, BuiltinClass):
        return (kind,)
    if function_kind(kind):
        classes = tuple(legacy_class(target) for target in kind.targets)
        if all(part is not None for part in classes):
            return classes
    return ()


def candidate(kind):
    return any(part.name in ORIGINS for choice in alternatives(kind) for part in builtin_classes(choice))


def is_ellipsis(kind):
    if kind == ELLIPSIS:
        return True
    return getattr(kind, '_native_typing_metadata', False) and kind.record.values == [Ellipsis]


def valid_parameter(kind):
    return all(builtin_classes(part) or isinstance(part, RuntimeGenericAlias)
               or part == 'none' or is_ellipsis(part) for part in alternatives(kind)) and kind is not None


def mark_ellipsis(model, plan, node):
    """Admit an ellipsis only in an original builtin generic argument."""
    if isinstance(node, ast.Constant) and node.value is Ellipsis:
        model.__dict__.setdefault('generic_ellipsis_sites', set()).add((plan.index, id(node)))
    elif isinstance(node, ast.Tuple):
        for child in node.elts:
            mark_ellipsis(model, plan, child)


def analyze(model, plan, node, owner, parameter, *, strict=True):
    from .native_classes import ClassUnsupported, shape

    origin, argument = shape(owner), shape(parameter)
    if not candidate(origin):
        return None
    result = model.cell(plan, node)
    if not model.final and any(
        field is None
        for part in alternatives(argument)
        for field in (part.fields if type(part) is TupleType else (part,))
    ):
        return result
    origins = [builtin_classes(part) for part in alternatives(origin)]
    layouts = [TupleType(part.fields) if type(part) is TupleType else TupleType((part,)) for part in alternatives(argument)]
    if (not all(group and all(part.name in ORIGINS for part in group) for group in origins)
            or not all(all(valid_parameter(field) for field in layout.fields) for layout in layouts)):
        if not strict:
            return None
        raise ClassUnsupported(node,'runtime GenericAlias construction needs builtin class arguments, nested builtin aliases, None or Ellipsis; dynamic type parameters require another metadata representation',
                               types=(('origin',origin),('parameters',argument)),proof='closed runtime generic alias arguments')
    for group in origins:
        for builtin in group:
            for layout in layouts:
                model.contribute(result,model.cell_for_kind(RuntimeGenericAlias(builtin.name,layout)),node)
    model.__dict__.setdefault('runtime_generic_alias_sites',set()).add((plan.index,id(node)))
    return model.remember(plan,node,result)


def class_projection(emitter, value, callback):
    from .native_aot_callables import function_kind
    from .native_callable_carriers import dispatch
    from .native_type_objects import legacy_class
    from .native_unions import project

    def branch(kind, code):
        if function_kind(kind):
            return dispatch(emitter,kind,code,lambda target,payload:callback(legacy_class(target)),borrow=True)
        return callback(kind)
    return project(value.kind,value.code,branch)


def emit(emitter,node,wanted):
    from .native_classes import Expression
    from .native_unions import project

    if (emitter.plan.index,id(node)) not in getattr(emitter.model,'runtime_generic_alias_sites',()):
        return None
    setup,owner=emitter.capture(emitter.expression(node.value))
    before,parameter=emitter.capture(emitter.expression(node.slice))

    def make(origin):
        def arguments(kind,code):
            layout=kind if type(kind) is TupleType else TupleType((kind,))
            value=f'({code}).clone()' if type(kind) is TupleType else f'(({code}).clone(),)'
            return emitter.coerce(Expression(f'Rc::new({value})',RuntimeGenericAlias(origin.name,layout)),wanted,node)
        return project(parameter.kind,parameter.code,arguments)
    code=class_projection(emitter,owner,make)
    return Expression('{'+setup+before+f'let _=&({owner.code});'+code+'}',wanted)


def _attribute_kind(model, kind, name):
    from .native_type_objects import class_kind
    if name=='__origin__':return class_kind(model,kind.origin)
    if name=='__args__':return kind.arguments
    if name=='__parameters__':return TupleType(())
    if name in {'__name__','__qualname__','__module__'}:return 'str'
    return None


def analyze_attribute(model,plan,node,receiver):
    from .native_classes import ClassUnsupported,shape
    kinds=alternatives(shape(receiver))
    if not kinds or not all(isinstance(kind,RuntimeGenericAlias) for kind in kinds):
        return None
    result=model.cell(plan,node)
    for kind in kinds:
        output=_attribute_kind(model,kind,node.attr)
        if output is None:
            raise ClassUnsupported(node,f'types.GenericAlias attribute {node.attr!r} requires its runtime descriptor or origin forwarding protocol',
                                   proof='runtime GenericAlias metadata')
        model.contribute(result,model.cell_for_kind(output),node)
    model.__dict__.setdefault('runtime_generic_alias_attributes',set()).add((plan.index,id(node)))
    return result


def emit_attribute(emitter,node):
    from .native import _string
    from .native_classes import Expression
    from .native_unions import project
    if (emitter.plan.index,id(node)) not in getattr(emitter.model,'runtime_generic_alias_attributes',()):
        return None
    setup,alias=emitter.capture(emitter.expression(node.value))
    wanted=emitter.kind(node)

    def branch(kind,code):
        output=_attribute_kind(emitter.model,kind,node.attr)
        if node.attr=='__args__':loaded=f'(*({code})).clone()'
        elif node.attr=='__origin__':loaded=output.rust
        elif node.attr=='__parameters__':loaded='()'
        else:loaded='NativeText::from('+_string('builtins' if node.attr=='__module__' else kind.origin)+')'
        return emitter.coerce(Expression(loaded,output),wanted,node)
    return Expression('{'+setup+f'let _=&({alias.code});'+project(alias.kind,alias.code,branch)+'}',wanted)


def show(emitter,value,node):
    from .native import _string
    from .native_classes import Expression
    from .native_unions import project

    def argument(kind,code):
        if isinstance(kind,RuntimeGenericAlias):
            return show(emitter,Expression(code,kind),node)
        if kind=='none':return '"None".to_owned()'
        if is_ellipsis(kind):return '"...".to_owned()'
        return class_projection(emitter,Expression(code,kind),lambda cls:_string('None' if cls.name=='NoneType' else cls.name)+'.to_owned()')

    origin=value.kind.origin
    if not value.kind.arguments.fields:return _string(origin+'[()]')+'.to_owned()'
    parts=[project(field,f'({value.code}).{index}',argument) for index,field in enumerate(value.kind.arguments.fields)]
    return 'format!("{}[{}]",'+_string(origin)+',['+','.join(parts)+'].join(", "))'


def comparison(emitter,operator,left,right,node):
    from .native_classes import ClassUnsupported,Expression
    from .native_unions import project

    if not any(isinstance(kind,RuntimeGenericAlias) for value in (left,right) for kind in alternatives(value.kind)):
        return None
    if not isinstance(operator,(ast.Eq,ast.NotEq,ast.Is,ast.IsNot)):
        raise ClassUnsupported(node,'runtime generic aliases support equality and identity; other operators require their Python GenericAlias protocol',
                               proof='runtime GenericAlias comparison')

    def equal(first,a,second,b):
        if isinstance(first,RuntimeGenericAlias) and isinstance(second,RuntimeGenericAlias):
            if first.origin!=second.origin or len(first.arguments.fields)!=len(second.arguments.fields):return 'false'
            parts=[]
            for index,(x,y) in enumerate(zip(first.arguments.fields,second.arguments.fields)):
                parts.append(project(x,f'({a}).{index}',lambda xkind,xcode:
                             project(y,f'({b}).{index}',lambda ykind,ycode:equal(xkind,xcode,ykind,ycode))))
            return '('+'&&'.join(parts)+')' if parts else 'true'
        if builtin_classes(first) and builtin_classes(second):
            return class_projection(emitter,Expression(a,first),lambda x:
                   class_projection(emitter,Expression(b,second),lambda y:str(x==y).lower()))
        return str(first==second or is_ellipsis(first) and is_ellipsis(second)).lower()

    def pair(first,a,second,b):
        if not isinstance(first,RuntimeGenericAlias) and not isinstance(second,RuntimeGenericAlias):
            return emitter.comparison(operator,Expression(a,first),Expression(b,second),node)
        if isinstance(operator,(ast.Is,ast.IsNot)):
            same=f'Rc::ptr_eq(&({a}),&({b}))' if first==second else 'false'
        else:
            same=equal(first,a,second,b)
        return '!('+same+')' if isinstance(operator,(ast.IsNot,ast.NotEq)) else same

    return project(left.kind,left.code,lambda first,a:project(right.kind,right.code,lambda second,b:pair(first,a,second,b)))
