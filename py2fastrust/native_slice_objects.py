"""Python slice objects: slice(stop), slice(start, stop[, step]).

A slice object holds three optional integers. Subscripting a list, tuple,
str, bytes, bytearray or array with it follows the same CPython slice rules
as the literal ``a[start:stop:step]`` form. ``start``, ``stop`` and ``step``
read the stored values, the object displays as ``slice(a, b, c)`` and is
always true. Other members (``indices``, comparisons, hashing) keep a
positioned diagnostic.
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


def _bound(emitter, value):
    from .native_unions import project, union_kind
    from .native_classes import Expression
    if union_kind(value.kind):
        return project(value.kind, value.code, lambda kind, code: _bound(emitter, Expression('(' + code + ').clone()', kind)))
    if value.kind == 'none':return 'None'
    return 'Some(' + emitter.number(value) + ')'


def emit_call(emitter, node):
    from .native_classes import Expression
    if _sites(emitter.model).get((emitter.plan.index, id(node))) != 'construct':return None
    setup, names = '', []
    for argument in node.args:
        before, value = emitter.capture(emitter.expression(argument))
        name = emitter.fresh()
        setup += before + 'let ' + name + ':Option<NativeInt>=' + _bound(emitter, value) + ';'
        names.append(name)
    if len(names) == 1:names = ['None', names[0], 'None']
    while len(names) < 3:names.append('None')
    return Expression('{' + setup + 'NativeSliceObject{start:' + names[0] + ',stop:' + names[1] + ',step:' + names[2] + '}}', SLICE)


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
    return RUNTIME if getattr(model, 'slice_objects_required', False) else ''
