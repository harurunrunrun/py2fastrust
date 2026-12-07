"""bisect/insort on builtin lists whose comparisons dispatch to source rich-comparison methods.

The loop follows CPython's internal_bisect_right/left: lo must be
non-negative, hi of None or -1 means len(a), every probe reads a[mid] afresh
(IndexError if a comparison callback shrank the list), bisect_right asks
``x < a[mid]`` and bisect_left ``a[mid] < x``, and the comparison result is
converted with its truth protocol. insort inserts at the found index the way
list.insert clamps it.
"""
import ast
from dataclasses import dataclass


@dataclass
class InstanceBisect:
    index: object
    truth: object


def _sites(model):
    if not hasattr(model, 'bisect_instance_sites'):model.bisect_instance_sites = {}
    return model.bisect_instance_sites


def analyze(model, plan, node, identity, bound, environment):
    from .native_classes import shape, Environment, InstanceType, ClassUnsupported
    from .native_types import alternatives
    from .native_union_sequences import branches
    lists = [source for source in branches(bound['a']) if source.tag == 'list']
    kinds = alternatives(shape(bound['x']))
    if len(lists) == 1:kinds = kinds + alternatives(shape(lists[0].args[0]))
    if not any(isinstance(kind, InstanceType) for kind in kinds):return None
    if len(lists) != 1 or len(alternatives(shape(bound['a']))) != 1:
        raise ClassUnsupported(node, 'source-object bisection is implemented on one builtin list receiver; mixed receivers need their own adapter', proof='bisection sequence storage')
    element = lists[0].args[0]
    right = not identity.name.endswith('_left')
    index = ('bisect_less', identity.name)
    truth = ('bisect_truth', identity.name)
    inside = Environment(environment)
    left_cell, right_cell = (bound['x'], element) if right else (element, bound['x'])
    result = model.operators.comparison(plan, node, index, ast.Lt(), left_cell, right_cell, inside)
    if result is None:return None
    from .native_source_lengths import analyze_truth
    analyze_truth(model, plan, node, result, inside, identity=truth)
    model.replace_environment(environment, model.join(environment, inside, node, ('bisect_comparison', identity.name)))
    site = InstanceBisect(index, truth)
    _sites(model)[(plan.index, id(node), identity.name)] = site
    return site


def emit(emitter, node, identity, owner, item, bounds, wanted):
    from .native_classes import Expression
    site = _sites(emitter.model).get((emitter.plan.index, id(node), identity.name))
    if site is None:return None
    mutating = identity.name.startswith('insort')
    right = not identity.name.endswith('_left')
    element = owner.kind.element
    items, value, lo, hi, mid, probe = (emitter.fresh() for _ in range(6))
    lo_error = emitter.at('Err::<(),String>("ValueError: lo must be non-negative".to_owned())', node)
    index_error = emitter.at('Err::<(),String>("IndexError: list index out of range".to_owned())', node)
    code = ('let ' + items + '=(' + owner.code + ').clone();let ' + value + '=(' + item.code + ').clone();'
            'let mut ' + lo + ':isize=' + bounds[0] + '.unwrap_or(0);if ' + lo + '<0{' + lo_error + ';}'
            'let mut ' + hi + ':isize=match ' + bounds[1] + '{None|Some(-1)=>' + items + '.borrow().len() as isize,Some(bound)=>bound};'
            'while ' + lo + '<' + hi + '{let ' + mid + '=((' + lo + ' as usize+' + hi + ' as usize)/2) as isize;'
            'let ' + probe + '={let view=' + items + '.borrow();if (' + mid + ' as usize)>=view.len(){drop(view);' + index_error + ';unreachable!()}else{view[' + mid + ' as usize].clone()}};')
    current = Expression(probe + '.clone()', element)
    other = Expression(value + '.clone()', item.kind)
    a, b = (other, current) if right else (current, other)
    compared = emitter.model.operators.emit_comparison(emitter, node, site.index, ast.Lt(), a, b)
    setup, compared = emitter.capture(compared)
    code += setup
    less = emitter.truth(compared, node, identity=site.truth)
    if right:code += 'if ' + less + '{' + hi + '=' + mid + ';}else{' + lo + '=' + mid + '+1;}}'
    else:code += 'if ' + less + '{' + lo + '=' + mid + '+1;}else{' + hi + '=' + mid + ';}}'
    if mutating:
        stored = emitter.coerce(Expression(value, item.kind), element, node)
        code += '{let at=(' + lo + ' as usize).min(' + items + '.borrow().len());let stored=' + stored + ';' + items + '.borrow_mut().insert(at,stored);}'
        return '{' + code + emitter.coerce(Expression('()', 'none'), wanted, node) + '}'
    return '{' + code + 'class_from_usize(' + lo + ' as usize)}'
