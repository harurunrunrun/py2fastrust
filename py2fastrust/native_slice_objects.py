"""Typed Python slice objects and their integer bounds.

A slice object holds three optional integers. Subscripting a list, tuple,
str, bytes, bytearray or array with it follows the same CPython slice rules
as the literal ``a[start:stop:step]`` form. ``start``, ``stop`` and ``step``
read the stored values, the object displays as ``slice(a, b, c)`` and is
always true. Source item protocols receive the same object for slice syntax.
"""
import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class SliceObjectType:
    _native_slice_object = True
    _native_immutable_value = True
    _native_reference_cloneable = True
    _native_owned_kinds = ()
    _native_python_type_name = 'slice'
    rust = 'NativeSliceObject'

    @property
    def _native_kind_tag(self):return 'slice_object'


SLICE = SliceObjectType()
BOUND_TAGS = frozenset({'int', 'bool', 'int_bool', 'none'})


def _bound_kind():
    from .native_types import union_type
    return union_type('int', 'none')


def _sites(model):
    if not hasattr(model, 'slice_object_sites'):model.slice_object_sites = {}
    return model.slice_object_sites


def analyze_call(model, plan, node, environment):
    from .native_classes import ClassUnsupported, shape, domain, Cell
    from .references import BuiltinIdentity
    function = node.func
    if isinstance(function, ast.Attribute) and function.attr == 'indices':
        receiver = model.expression(plan, function.value, environment)
        if domain(shape(receiver)) != 'slice':
            return None
        if node.keywords or len(node.args) != 1 or isinstance(node.args[0], ast.Starred):
            raise ClassUnsupported(node, 'slice.indices() requires one positional length', proof='slice indices signature')
        length = shape(model.expression(plan, node.args[0], environment))
        if length is None and not model.final:
            return model.cell(plan, node)
        from .native_types import alternatives
        if not all(domain(kind) in BOUND_TAGS - {'none'} for kind in alternatives(length)):
            raise ClassUnsupported(node.args[0], 'slice.indices() needs an integral length; user __index__ is unsupported here', types=(('length', length),), proof='slice indices integer length')
        _sites(model)[plan.index, id(node)] = 'indices'
        model.slice_indices_required = True
        return model.cell(plan, node, 'tuple', tuple(Cell('int') for _ in range(3)))
    if not isinstance(function, ast.Name) or model.builtin_identity(plan, function, environment) != BuiltinIdentity('slice'):return None
    if node.keywords or not 1 <= len(node.args) <= 3 or any(isinstance(argument, ast.Starred) for argument in node.args):
        raise ClassUnsupported(node, 'this slice() call needs keyword, starred or arity-error handling; slice() with one to three positional arguments is implemented', proof='slice constructor signature')
    from .native_types import alternatives
    for argument in node.args:
        kind = shape(model.expression(plan, argument, environment))
        if kind is None and not model.final:return model.cell(plan, node)
        if not all(domain(part) in BOUND_TAGS for part in alternatives(kind)):
            raise ClassUnsupported(argument, 'slice() stores arbitrary objects; only integer and None bounds are implemented natively', types=(('bound', kind),), proof='native slice object bounds')
    _sites(model)[(plan.index, id(node))] = 'construct'
    model.slice_objects_required = True
    return model.cell(plan, node, SLICE)


def analyze_literal(model, plan, node, environment):
    from .native_classes import ClassUnsupported, domain, shape
    from .native_types import alternatives

    for bound in (node.lower, node.upper, node.step):
        if bound is None:
            continue
        kind = shape(model.expression(plan, bound, environment))
        if kind is None and not model.final:
            return model.cell(plan, node)
        if not all(domain(part) in BOUND_TAGS for part in alternatives(kind)):
            raise ClassUnsupported(bound, 'the source slice key would store a nonintegral bound; the native slice carrier supports integers and None', types=(('bound', kind),), proof='source slice object bound layout')
    model.slice_objects_required = True
    return model.cell(plan, node, SLICE)


def _bound(emitter, value):
    from .native_unions import project, union_kind
    from .native_classes import Expression
    if union_kind(value.kind):
        return project(value.kind, value.code, lambda kind, code: _bound(emitter, Expression('(' + code + ').clone()', kind)))
    if value.kind == 'none':return 'None'
    return 'Some(' + emitter.number(value) + ')'


def _emit_object(emitter, bounds):
    from .native_classes import Expression
    setup, names = '', []
    for argument in bounds:
        if argument is None:
            names.append('None')
            continue
        before, value = emitter.capture(emitter.expression(argument))
        name = emitter.fresh()
        setup += before + 'let ' + name + ':Option<NativeInt>=' + _bound(emitter, value) + ';'
        names.append(name)
    return Expression('{' + setup + 'NativeSliceObject{start:' + names[0] + ',stop:' + names[1] + ',step:' + names[2] + '}}', SLICE)


def emit_literal(emitter, node):
    return _emit_object(emitter, (node.lower, node.upper, node.step))


def emit_call(emitter, node):
    from .native_classes import Expression
    site = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if site == 'indices':
        before, receiver = emitter.capture(emitter.expression(node.func.value))
        after, length = emitter.capture(emitter.expression(node.args[0]))
        call = 'native_slice_object_indices(&' + receiver.code + ',' + emitter.number(length) + ')'
        return Expression('{' + before + after + emitter.at(call, node) + '}', emitter.kind(node))
    if site == 'construct':
        bounds = tuple(node.args)
        if len(bounds) == 1:
            bounds = (None, bounds[0], None)
        elif len(bounds) == 2:
            bounds += (None,)
        return _emit_object(emitter, bounds)
    return None


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import shape, domain
    if node.attr not in ('start', 'stop', 'step') or domain(shape(receiver)) != 'slice':return None
    _sites(model)[(plan.index, id(node))] = node.attr
    return model.remember(plan, node, model.cell_for_kind(_bound_kind()))


def emit_attribute(emitter, node):
    from .native_classes import Expression
    attr = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if attr not in ('start', 'stop', 'step'):return None
    before, value = emitter.capture(emitter.expression(node.value))
    return Expression('{' + before + '(' + value.code + ').' + attr + '.clone()}', _bound_kind())


def bounds(emitter, value):
    """The (start, stop, step) bound expressions of a captured slice object."""
    from .native_classes import Expression
    kind = _bound_kind()
    return [Expression('(' + value.code + ').' + name + '.clone()', kind) for name in ('start', 'stop', 'step')]


def show(emitter, value):
    return 'native_slice_text(&(' + value.code + '))'


RUNTIME = r'''
#[derive(Clone,Debug)]
struct NativeSliceObject{start:Option<NativeInt>,stop:Option<NativeInt>,step:Option<NativeInt>}
fn native_slice_text(value:&NativeSliceObject)->String{
 let part=|bound:&Option<NativeInt>|match bound{Some(number)=>number.to_string(),None=>"None".to_owned()};
 format!("slice({}, {}, {})",part(&value.start),part(&value.stop),part(&value.step))
}
'''


def runtime(model):
    if not getattr(model, 'slice_objects_required', False):
        return ''
    if not getattr(model, 'slice_indices_required', False):
        return RUNTIME
    return RUNTIME + (BIG_INDICES if model.integer == 'bigint' else FIXED_INDICES)


FIXED_INDICES = r'''
fn native_slice_object_indices(value:&NativeSliceObject,length:NativeInt)->Result<(NativeInt,NativeInt,NativeInt),String>{
 if length<0{return Err("ValueError: length should not be negative".to_owned());}
 let step=value.step.unwrap_or(1);
 if step==0{return Err("ValueError: slice step cannot be zero".to_owned());}
 let (lower,upper)=if step<0{(-1,length-1)}else{(0,length)};
 let bound=|index:NativeInt| {
  let adjusted=if index<0{index+length}else{index};
  adjusted.clamp(lower,upper)
 };
 let start=value.start.map(bound).unwrap_or(if step<0{upper}else{lower});
 let stop=value.stop.map(bound).unwrap_or(if step<0{lower}else{upper});
 Ok((start,stop,step))
}
'''


BIG_INDICES = r'''
fn native_slice_object_indices(value:&NativeSliceObject,length:NativeInt)->Result<(NativeInt,NativeInt,NativeInt),String>{
 if length.is_negative(){return Err("ValueError: length should not be negative".to_owned());}
 let one=Int::from_i128(1);
 let step=value.step.clone().unwrap_or_else(||one.clone());
 if step.is_zero(){return Err("ValueError: slice step cannot be zero".to_owned());}
 let backward=step.is_negative();
 let (lower,upper)=if backward{(Int::from_i128(-1),length.sub(&one))}else{(Int::from_i128(0),length.clone())};
 let bound=|index:&Int| {
  let adjusted=if index.is_negative(){index.add(&length)}else{index.clone()};
  if adjusted<lower{lower.clone()}else if adjusted>upper{upper.clone()}else{adjusted}
 };
 let start=value.start.as_ref().map(bound).unwrap_or_else(||if backward{upper.clone()}else{lower.clone()});
 let stop=value.stop.as_ref().map(bound).unwrap_or_else(||if backward{lower}else{upper});
 Ok((start,stop,step))
}
'''
