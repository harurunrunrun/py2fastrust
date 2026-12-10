"""Observed exception arguments taken from a source with region's actual outcome."""
import ast
from dataclasses import dataclass

from .native_caught_exceptions import CaughtException


@dataclass(frozen=True)
class ContextExceptionValue(CaughtException):
    _native_stored_reference = True


@dataclass(frozen=True)
class ContextExceptionClass:
    _native_kind_tag = 'context_exception_class'
    _native_context_metadata = True
    _native_stored_reference = True
    _native_reference_cloneable = True
    rust = 'Rc<NativeError>'


@dataclass(frozen=True)
class ContextTraceback:
    _native_kind_tag = 'context_traceback'
    _native_context_metadata = True
    _native_stored_reference = True
    _native_reference_cloneable = True
    rust = 'ClassContextTraceback'


EXCEPTION_CLASS = ContextExceptionClass()
TRACEBACK = ContextTraceback()


def observed_arguments(model, method, binding):
    """Recover positional observations from original scoped loads, also in child scopes."""
    from .native_classes import Cell, ClassUnsupported
    from .native_context_managers import ERASED
    from .references import BuiltinIdentity

    from_parameters = {}
    for name, source in zip(binding.parameters, binding.sources):
        if source.kind == 'argument':
            from_parameters[name] = {source.index}
        elif source.kind == 'variadic':
            positions = {part.index for part in source.items if part.kind == 'argument'}
            if positions:
                from_parameters[name] = positions
    scope = model.unit.scope_for(method.node).ordinal
    observed = set()
    for load in model.unit.bindings:
        if load.owner == scope and load.role == 'load' and load.name in from_parameters:
            observed.update(from_parameters.pop(load.name))
    # Reflection of local frame storage still lacks a Python frame object.
    for value in ast.walk(method.node):
        if isinstance(value, ast.Name) and isinstance(value.ctx, ast.Load):
            identity = model.builtin_identity(method, value, {})
            if isinstance(identity, BuiltinIdentity) and identity.name in {'locals', 'eval', 'exec', 'vars'}:
                raise ClassUnsupported(value, 'source __exit__ frame introspection needs a Python frame and its current locals',
                                       proof='source context cleanup frame metadata')
        if isinstance(value, ast.Attribute) and value.attr in {'_getframe', 'currentframe', 'f_locals', 'f_back'}:
            raise ClassUnsupported(value, 'source __exit__ frame metadata lookup needs Python frame objects',
                                   proof='source context cleanup frame metadata')
    known = getattr(method, 'erased_context_parameters', set())
    erased = set(from_parameters)
    for name in erased - known:
        method.arguments[name] = Cell(ERASED)
    method.erased_context_parameters = known | erased
    return observed


def analyze_inputs(model, item, observed, may_raise):
    from .native_context_managers import ERASED
    from .native_types import union_type

    if observed and may_raise:
        model.exceptions.require(item.context_expr)
    if 1 in observed and may_raise:
        model.native_caught_exceptions_used = True
    if 2 in observed and may_raise:
        model.native_context_tracebacks = True
    site = model.unit.ordinal(item.context_expr)
    actual = EXCEPTION_CLASS, ContextExceptionValue(site, None), TRACEBACK
    return tuple((union_type('none', kind) if may_raise else 'none') if index in observed else ERASED
                 for index, kind in enumerate(actual))


def emit_inputs(emitter, node, inputs, outcome):
    from .native_classes import Expression
    from .native_unions import union_kind
    from .native_types import alternatives

    snapshot = emitter.fresh()
    setup = f'let {snapshot}={outcome}.as_ref().err().map(|error|Rc::new(error.clone()));' if any(union_kind(kind) for kind in inputs) else ''
    values = []
    for kind in inputs:
        if not union_kind(kind):
            values.append(Expression('()', kind))
            continue
        leaf = next(part for part in alternatives(kind) if part != 'none')
        error = emitter.fresh()
        missing = emitter.coerce(Expression('()', 'none'), kind, node)
        if leaf == TRACEBACK:
            value = Expression(f'ClassContextTraceback{{error:{error}.clone(),depth:0}}', leaf)
            present = emitter.coerce(value, kind, node)
            code = (f'match &{snapshot}{{Some({error}) if class_with_trace_length({error})>0=>'
                    f'{present},_=>{missing}}}')
        else:
            value = Expression(error + '.clone()', leaf)
            present = emitter.coerce(value, kind, node)
            code = f'match &{snapshot}{{Some({error})=>{present},None=>{missing}}}'
        values.append(Expression(code, kind))
    return setup, values


def comparison(emitter, operator, left, right, node):
    from .native_classes import ClassUnsupported
    from .native_exception_values import ExceptionClass, ExceptionValue
    from .native import _string

    kinds = (ContextExceptionClass, ContextTraceback, ContextExceptionValue)
    if not isinstance(left.kind, kinds) and not isinstance(right.kind, kinds):
        return None
    if not isinstance(operator, (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)):
        return None
    first, second = (left, right) if isinstance(left.kind, kinds) else (right, left)
    negate = isinstance(operator, (ast.IsNot, ast.NotEq))
    if second.kind == 'none' and (isinstance(operator, (ast.Is, ast.IsNot)) or not isinstance(first.kind, ContextExceptionValue)):
        return str(negate).lower()
    if first.kind == EXCEPTION_CLASS and isinstance(second.kind, ExceptionClass):
        data = '(' + first.code + ')'
        same = data + '.exception_kind==Some(ClassExceptionKind::' + second.kind.rust_name + ')'
        if second.kind.ordinal is None:
            same = '(' + same + '||(' + data + '.exception_kind.is_none()&&class_with_exception_name(&'
            same += data + ')==' + _string(second.kind.name) + '))'
            emitter.model.native_context_exception_names = True
    elif isinstance(first.kind, ContextExceptionValue) and isinstance(second.kind, ExceptionValue) and isinstance(operator, (ast.Is, ast.IsNot)):
        same = '(' + first.code + ').origin.as_ref().is_some_and(|origin|Rc::ptr_eq(origin,&(' + second.code + ').trace))'
    else:
        raise ClassUnsupported(node, 'this __exit__ exception metadata comparison needs a retained Python object identity or rich comparison protocol',
                               types=(('left', left.kind), ('right', right.kind)), proof='comparable context exception metadata')
    return '!(' + same + ')' if negate else same


def matches_class(emitter, code, target):
    """Test a retained native exception against a proved static exception class."""
    from .native_exception_values import CLASSES, exception_subclass
    from .native_exception_handlers import _CLASSES, covered_names
    from .native import _string

    known = [*CLASSES.values(), *getattr(emitter.model, 'user_exceptions', {}).values()]
    variants = ['ClassExceptionKind::' + owner.rust_name for owner in known if exception_subclass(owner, target)]
    data = '(' + code + ')'
    if target.ordinal is not None:
        return 'matches!(' + data + '.exception_kind,Some(' + '|'.join(variants) + '))' if variants else 'false'
    names = covered_names(target.name) if target.name in _CLASSES else {target.name}
    emitter.model.native_context_exception_names = True
    fallback = 'matches!(class_with_exception_name(&' + data + '),' + '|'.join(_string(name) for name in sorted(names)) + ')'
    if not variants:
        return '(' + data + '.exception_kind.is_none()&&' + fallback + ')'
    return (f'match {data}.exception_kind{{Some({"|".join(variants)})=>true,Some(_)=>false,None=>{fallback}}}')


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives, union_type

    kinds = alternatives(shape(receiver))
    if not any(kind in (EXCEPTION_CLASS, TRACEBACK) for kind in kinds):
        return None
    members = [kind for kind in kinds if kind != 'none']
    supported = {TRACEBACK: {'tb_lineno': 'int', 'tb_next': union_type('none', TRACEBACK)},
                 EXCEPTION_CLASS: {'__name__': 'str'}}
    if len(members) != 1 or node.attr not in supported.get(members[0], {}):
        raise ClassUnsupported(node, 'context exception metadata attribute '+repr(node.attr)+' needs Python class or traceback frame metadata',
                               types=(('receiver', shape(receiver)),), proof='native context exception metadata field')
    model.__dict__.setdefault('native_context_metadata_attributes', set()).add((plan.index, id(node)))
    return model.remember(plan, node, model.cell_for_kind(supported[members[0]][node.attr]))


def emit_attribute(emitter, node, wanted):
    from .native_classes import Expression
    from .native_unions import project
    from .native import _string

    if (emitter.plan.index, id(node)) not in getattr(emitter.model, 'native_context_metadata_attributes', ()):
        return None
    before, value = emitter.capture(emitter.expression(node.value))

    def read(kind, code):
        if kind == 'none':
            message = _string("AttributeError: 'NoneType' object has no attribute " + repr(node.attr))
            return emitter.at('Err::<'+emitter.rust_type(wanted)+',String>('+message+'.to_owned())', node)
        if node.attr == '__name__':
            emitter.model.native_context_exception_names = True
            return emitter.coerce(Expression('NativeText::from(class_with_exception_name(&('+code+')))', 'str'), wanted, node)
        if node.attr == 'tb_lineno':
            line = 'class_with_trace_line(&('+code+'))'
            result = 'Int::from_i128('+line+' as i128)' if emitter.model.integer == 'bigint' else line+' as NativeInt'
            return emitter.coerce(Expression(result, 'int'), wanted, node)
        current = emitter.fresh()
        next_ = emitter.coerce(Expression('ClassContextTraceback{error:'+current+'.error.clone(),depth:'+current+'.depth+1}', TRACEBACK), wanted, node)
        absent = emitter.coerce(Expression('()', 'none'), wanted, node)
        return ('{let '+current+'=&('+code+');if '+current+'.depth+1<class_with_trace_length(&'+current+'.error){'
                +next_+'}else{'+absent+'}}')

    return Expression('{' + before + project(value.kind, value.code, read) + '}', wanted)


def runtime(model):
    parts = []
    if getattr(model, 'native_context_tracebacks', False):
        parts.append(r'''
#[derive(Clone)]
struct ClassContextTraceback{error:Rc<NativeError>,depth:usize}
fn class_with_trace_length(error:&NativeError)->usize{error.frames.len()+usize::from(error.origin_visible)}
fn class_with_trace_line(trace:&ClassContextTraceback)->usize{
    let error=&trace.error;
    error.frames.iter().rev().nth(trace.depth).map_or(error.line,|(line,_)|*line)
}
''')
    if getattr(model, 'native_context_exception_names', False):
        parts.append(r'''
fn class_with_exception_name(error:&NativeError)->&str{
    __NATIVE_EXIT_TYPE__
    if let Some(payload)=&error.payload{return payload.class_name();}
    error.message.split_once(':').map_or(error.message.as_str(),|(name,_)|name)
}
''')
    termination = 'if error.native_exit.is_some(){return \"SystemExit\";}' if getattr(model, 'native_exit_used', False) else ''
    return '\n'.join(parts).replace('__NATIVE_EXIT_TYPE__', termination)
