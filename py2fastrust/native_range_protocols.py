"""Retained range objects on class frames (Objects/rangeobject.c, 3.14).

len() uses the structural length and raises OverflowError beyond
sys.maxsize. Integer membership, count() and index() test the bounds and
the step remainder without iterating; index() raises "range.index(x): x not
in range". start/stop/step read the fields. Two ranges are equal when they have
the same length and, when nonempty, the same start and (beyond one element)
the same step. str()/repr() spell range(start, stop[, step]).
"""
import ast

INTEGRAL = frozenset({'int', 'bool', 'int_bool'})
FIELDS = ('start', 'stop', 'step')


def _sites(model):
    if not hasattr(model, 'range_protocol_sites'):model.range_protocol_sites = {}
    return model.range_protocol_sites


def require(model):
    model.native_range_protocols_required = True
    # class_range_structural_length lives in the frame-slice range runtime.
    model.native_range_slices_required = True
    model.native_frame_slices_required = True


def _is_range(kind):
    from .native_classes import domain
    return domain(kind) == 'range'


def requires_index_frames(unit, analysis):
    from .native_range_slices import has_range_value
    from .native_types import alternatives

    owners = {unit.ordinal(node.value) for node in ast.walk(unit.tree)
              if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) and not isinstance(node.slice, ast.Slice)}
    return any('range' in alternatives(facts.expressions.get(owner))
               or has_range_value(facts.values.get(owner), analysis.heap)
               for facts in analysis.scopes.values() for owner in owners)


def length(emitter, node, value):
    require(emitter.model)
    return emitter.at('class_range_len(&(' + value.code + '))', node)


def show(emitter, value):
    require(emitter.model)
    return 'class_range_text(&(' + value.code + '))'


def _number(emitter, value):
    number = emitter.number(value)
    return '&(' + number + ')' if emitter.model.integer == 'bigint' else '(' + number + ')'


def comparison(emitter, operator, left, right, node):
    if isinstance(operator, (ast.In, ast.NotIn)) and _is_range(right.kind) and left.kind in INTEGRAL:
        require(emitter.model)
        code = 'class_range_contains(&(' + right.code + '),' + _number(emitter, left) + ')'
        return '!(' + code + ')' if isinstance(operator, ast.NotIn) else code
    if isinstance(operator, (ast.Eq, ast.NotEq)) and (_is_range(left.kind) or _is_range(right.kind)):
        if _is_range(left.kind) and _is_range(right.kind):
            require(emitter.model)
            code = 'class_range_equal(&(' + left.code + '),&(' + right.code + '))'
        else:code = 'false'
        return '!(' + code + ')' if isinstance(operator, ast.NotEq) else code
    return None


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import shape
    if node.attr not in FIELDS or not _is_range(shape(receiver)):return None
    _sites(model)[(plan.index, id(node))] = node.attr
    return model.cell(plan, node, 'int')


def emit_attribute(emitter, node):
    from .native_classes import Expression
    attr = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if attr not in FIELDS:return None
    before, value = emitter.capture(emitter.expression(node.value))
    return Expression('{' + before + '(' + value.code + ').' + attr + '.clone()}', 'int')


def analyze_call(model, plan, node, environment):
    from .native_classes import shape, ClassUnsupported
    from .native_types import alternatives
    function = node.func
    if not isinstance(function, ast.Attribute) or function.attr not in ('count', 'index'):return None
    receiver = model.expression(plan, function.value, environment)
    if not _is_range(shape(receiver)):return None
    if node.keywords or len(node.args) != 1 or isinstance(node.args[0], ast.Starred):
        raise ClassUnsupported(node, 'range.' + function.attr + '() takes exactly one argument; other call shapes need the TypeError path', proof='range method signature')
    value = model.expression(plan, node.args[0], environment)
    kinds = alternatives(shape(value))
    if any(kind is None for kind in kinds or (None,)):
        if not model.final:return model.cell(plan, node)
    if not set(kinds) <= INTEGRAL:
        raise ClassUnsupported(node, 'range.' + function.attr + '() of a non-integer value needs the sequence == scan; integer operands are implemented', types=(('value', shape(value)),), proof='range search protocol')
    _sites(model)[(plan.index, id(node))] = function.attr
    return model.cell(plan, node, 'int')


def emit_call(emitter, node):
    from .native_classes import Expression
    from .native_unions import project, union_kind
    name = _sites(emitter.model).get((emitter.plan.index, id(node)))
    if name not in ('count', 'index') or not isinstance(node.func, ast.Attribute):return None
    require(emitter.model)
    before, owner = emitter.capture(emitter.expression(node.func.value))
    setup, value = emitter.capture(emitter.expression(node.args[0]))

    def leaf(kind, code):
        item = Expression('(' + code + ').clone()', kind)
        if name == 'count':
            return 'class_from_usize(class_range_contains(&(' + owner.code + '),' + _number(emitter, item) + ') as usize)'
        missing = emitter.at('Err::<NativeInt,String>("ValueError: range.index(x): x not in range".to_owned())', node)
        return 'match class_range_index(&(' + owner.code + '),' + _number(emitter, item) + '){Some(index)=>index,None=>' + missing + '}'
    code = project(value.kind, value.code, leaf) if union_kind(value.kind) else leaf(value.kind, value.code)
    return Expression('{' + before + setup + code + '}', 'int')


FIXED = r'''
fn class_range_len(source:&ClassRange)->Result<usize,String>{
 let length=class_range_structural_length(source);
 if length>isize::MAX as u128{return Err("OverflowError: Python int too large to convert to C ssize_t".to_owned());}
 Ok(length as usize)
}
fn class_range_distance(source:&ClassRange,value:NativeInt)->Option<u128>{
 let inside=if source.step>0{source.start<=value&&value<source.stop}else{source.stop<value&&value<=source.start};
 if !inside{return None;}
 let distance=if source.step>0{(value as u128).wrapping_sub(source.start as u128)}else{(source.start as u128).wrapping_sub(value as u128)};
 let step=source.step.unsigned_abs()as u128;
 if distance%step==0{Some(distance/step)}else{None}
}
fn class_range_contains(source:&ClassRange,value:NativeInt)->bool{class_range_distance(source,value).is_some()}
fn class_range_index(source:&ClassRange,value:NativeInt)->Option<NativeInt>{class_range_distance(source,value).map(|index|index as NativeInt)}
fn class_range_equal(left:&ClassRange,right:&ClassRange)->bool{
 let length=class_range_structural_length(left);
 if length!=class_range_structural_length(right){return false;}
 length==0||left.start==right.start&&(length==1||left.step==right.step)
}
fn class_range_item(source:&ClassRange,index:usize)->NativeInt{
 // index < len(range): the element is within the start/stop bounds.
 (source.start as i128+index as i128*source.step as i128) as NativeInt
}
fn class_range_text(source:&ClassRange)->String{
 if source.step==1{format!("range({}, {})",source.start,source.stop)}else{format!("range({}, {}, {})",source.start,source.stop,source.step)}
}
'''

BIG = r'''
fn class_range_len(source:&ClassRange)->Result<usize,String>{
 class_range_structural_length(source).to_i128().filter(|length|*length<=isize::MAX as i128).map(|length|length as usize)
  .ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())
}
fn class_range_index(source:&ClassRange,value:&Int)->Option<Int>{
 let inside=if source.step.is_negative(){source.stop<*value&&*value<=source.start}else{source.start<=*value&&*value<source.stop};
 if !inside{return None;}
 let (quotient,remainder)=value.sub(&source.start).divmod(&source.step).expect("nonzero range step");
 if remainder.is_zero(){Some(quotient)}else{None}
}
fn class_range_contains(source:&ClassRange,value:&Int)->bool{class_range_index(source,value).is_some()}
fn class_range_equal(left:&ClassRange,right:&ClassRange)->bool{
 let length=class_range_structural_length(left);
 if length!=class_range_structural_length(right){return false;}
 let one=Int::from_i128(1);
 length.is_zero()||left.start==right.start&&(length==one||left.step==right.step)
}
fn class_range_item(source:&ClassRange,index:usize)->Int{source.start.add(&Int::from_i128(index as i128).mul(&source.step))}
fn class_range_text(source:&ClassRange)->String{
 if source.step==Int::from_i128(1){format!("range({}, {})",source.start.to_string(),source.stop.to_string())}
 else{format!("range({}, {}, {})",source.start.to_string(),source.stop.to_string(),source.step.to_string())}
}
'''


def emit_item_at(emitter, node, owner, index):
    """Read a range by its full integer index, independently of len(range)."""
    from .native_classes import Expression

    emitter.model.native_range_slices_required = True
    emitter.model.native_frame_slices_required = True
    length, position = emitter.fresh(), emitter.fresh()
    missing = emitter.at('Err::<NativeInt,String>("IndexError: range object index out of range".to_owned())', node)
    setup = f'let {length}=class_range_structural_length(&({owner.code}));let {position}={index.code};'
    if emitter.model.integer == 'bigint':
        normalized = f'let {position}=if {position}.is_negative(){{{position}.add(&{length})}}else{{{position}}};'
        check = f'{position}.is_negative()||{position}>={length}'
        value = f'{owner.code}.start.add(&{position}.mul(&{owner.code}.step))'
        code = setup + normalized + f'if {check}{{{missing}}}else{{{value}}}'
    else:
        normalized = f'let {position}=if {position}<0{{{length}.checked_sub({position}.unsigned_abs() as u128)}}else{{Some({position} as u128)}};'
        value = f'{owner.code}.start.wrapping_add(({position} as NativeInt).wrapping_mul({owner.code}.step))'
        code = setup + normalized + f'match {position}{{Some({position}) if {position}<{length}=>{value},_=>{missing}}}'
    return Expression('{' + code + '}', 'int')


def runtime(model):
    if not getattr(model, 'native_range_protocols_required', False):return ''
    return BIG if model.integer == 'bigint' else FIXED
