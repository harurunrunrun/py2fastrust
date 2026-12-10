"""Prove containers whose stored values refer only to their original owner."""

import ast
from dataclasses import dataclass, field

from .native_constraints import Allocation, Variable


def proven_sites(unit, analysis):
    """A single allocation occurrence lets a heap-site alias denote the receiver."""
    if analysis is None:
        return {}
    candidates = {}
    for field, value in analysis.heap.items():
        if not isinstance(field, Variable) or field.field not in {'element', 'value'}:
            continue
        category = 'list' if field.field == 'element' else 'dict'
        allocation = Allocation(field.allocation, category)
        if value.unknown or value.alternatives != frozenset({allocation}):
            continue
        context, position = allocation.site
        if context == (None, ()):
            candidates[position] = category
    if not candidates:
        return {}
    nodes = {unit.ordinal(node): node for node in ast.walk(unit.tree)}
    parents = {id(child): parent for parent in nodes.values() for child in ast.iter_child_nodes(parent)}
    repeated = (ast.For, ast.AsyncFor, ast.While, ast.FunctionDef, ast.AsyncFunctionDef,
                ast.Lambda, ast.ClassDef, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
    proven = {}
    for position, category in candidates.items():
        node = nodes.get(position)
        if category == 'list':
            if not isinstance(node, ast.List) or node.elts:
                continue
        elif not isinstance(node, ast.Dict) or node.keys:
            continue
        parent = parents.get(id(node))
        while parent is not None and not isinstance(parent, repeated):
            parent = parents.get(id(parent))
        if parent is None:
            proven[position] = category
    return proven


@dataclass(frozen=True)
class SelfContainer:
    position: int
    category: str
    mapping: object = field(default=None, compare=False, hash=False, repr=False)
    _native_stored_reference = True
    _native_reference_cloneable = True

    @property
    def _native_kind_tag(self):
        return 'self_container_' + str(self.position)

    @property
    def _native_python_type_name(self):
        return self.category

    @property
    def _native_owned_kinds(self):
        return () if self.mapping is None else (self.mapping,)

    def rust_type(self, emitter):
        if self.mapping is None:
            return 'Rc<RefCell<usize>>'
        return emitter.rust_type(self.mapping)


def prepare(model):
    selection = model.frame_selection
    model.self_container_sites = proven_sites(model.unit, selection.analysis) if selection is not None else {}


def allocation(model, plan, node):
    from .native_classes import Cell

    sites = getattr(model, 'self_container_sites', None)
    if not sites or not isinstance(node, (ast.List, ast.Dict)):
        return None
    position = model.unit.ordinal(node)
    category = sites.get(position)
    if category is None:
        return None
    kinds = model.__dict__.setdefault('self_container_kinds', {})
    if position not in kinds:
        backing = None
        if category == 'dict':
            record = model.mappings.record(plan, node, 'dict', identity='self_values')
            record.value = Cell('none')
            backing = record.kind
        kinds[position] = SelfContainer(position, category, backing)
    return model.cell(plan, node, kinds[position])


def emit_allocation(emitter, node, kind):
    from .native_classes import Expression

    if kind.mapping is None:
        return Expression('Rc::new(RefCell::new(0usize))', kind)
    record = kind.mapping.record
    record.emitted = True
    return Expression(emitter.model.mappings._new(emitter, record), kind)


def _prove_owner(model, node, kind, value):
    from .native_classes import ClassUnsupported, shape
    from .native_guard_flow import AnalysisPending

    actual = shape(value)
    if actual is None and not model.final:
        raise AnalysisPending()
    if actual != kind:
        raise ClassUnsupported(node, 'this recursive container write needs a value proved to be its own receiver',
                               types=(('value', actual),), proof='single original self reference')


def _check_index(model, node, kind, index, *, write=False):
    from .native_classes import ClassUnsupported, shape
    from .native_guard_flow import AnalysisPending
    from .native_union_sequences import INTEGRAL

    actual = shape(index)
    if actual is None and not model.final:
        raise AnalysisPending()
    if kind.category == 'list':
        if actual not in INTEGRAL:
            raise ClassUnsupported(node, 'indexing self-reference list storage requires a native integer index',
                                   types=(('index', actual),), proof='typed recursive list index')
    elif write:
        model.mappings.contribute_key(kind.mapping.record, index, node)


def analyze_item(model, plan, node, owner, index, value=None):
    from .native_classes import shape

    kind = shape(owner)
    if not isinstance(kind, SelfContainer):
        return None
    _check_index(model, node, kind, index, write=value is not None)
    if value is not None:
        _prove_owner(model, node, kind, value)
    model.exceptions.require(node)
    return model.remember(plan, node, owner if value is None else value)


def emit_item(emitter, node, owner, index, value=None):
    from .native_classes import Expression

    kind = owner.kind
    if kind.category == 'list':
        offset = 'class_index(&(' + emitter.number(index) + '),*' + owner.code + '.borrow())'
        label = 'list index' if value is None else 'list assignment index'
        checked = emitter.at(offset+'.map_err(|error|class_index_error(error,"IndexError: '+label+' out of range"))', node)
        code = checked + ';'
    else:
        backing = Expression(owner.code, kind.mapping)
        if value is None:
            code = emitter.model.mappings.emit_get(emitter, node, backing, index, 'none').code + ';'
        else:
            code = emitter.model.mappings.emit_store(emitter, node, backing, index, Expression('()', 'none'))
    if value is None:
        return Expression('{' + code + owner.code + '.clone()}', kind)
    return '{let _=' + value.code + ';' + code + '};'


def analyze_call(model, plan, node, environment):
    from .native_classes import ClassUnsupported, shape

    function = node.func
    if (not getattr(model, 'self_container_sites', None) or not isinstance(function, ast.Attribute)
            or function.attr not in {'append', 'clear'}):
        return None
    receiver = model.expression(plan, function.value, environment)
    kind = shape(receiver)
    if not isinstance(kind, SelfContainer):
        return None
    count = int(function.attr == 'append')
    if len(node.args) != count or node.keywords or any(isinstance(arg, ast.Starred) for arg in node.args):
        raise ClassUnsupported(node, 'this recursive container method call requires its ordinary positional signature',
                               proof='recursive container method arguments')
    if count:
        if kind.category != 'list':
            raise ClassUnsupported(node, 'dict has no append operation', proof='recursive container method availability')
        _prove_owner(model, node, kind, model.expression(plan, node.args[0], environment))
        model.exceptions.require(node)
    model.__dict__.setdefault('self_container_calls', {})[plan.index, id(node)] = function.attr
    return model.cell(plan, node, 'none')


def emit_call(emitter, node):
    from .native_classes import Expression

    method = getattr(emitter.model, 'self_container_calls', {}).get((emitter.plan.index, id(node)))
    if method is None:
        return None
    before, receiver = emitter.capture(emitter.expression(node.func.value))
    if method == 'append':
        before += 'let _=' + emitter.expression(node.args[0]).code + ';'
        size = emitter.fresh()
        before += 'let mut ' + size + '=' + receiver.code + '.borrow_mut();'
        grown = size + '.checked_add(1).filter(|length|*length<=isize::MAX as usize)'
        value = emitter.at(grown + '.ok_or_else(||"MemoryError: cannot allocate list".to_owned())', node)
        code = '*' + size + '=' + value + ';'
    elif receiver.kind.mapping is None:
        code = '*' + receiver.code + '.borrow_mut()=0;'
    else:
        backing = Expression(receiver.code, receiver.kind.mapping)
        code = emitter.model.mappings.emit_clear(backing).code + ';'
    return Expression('{' + before + code + '}', 'none')


def length(value):
    if value.kind.mapping is None:
        return '*' + value.code + '.borrow()'
    return value.code + '.borrow().len()'


def show_list(emitter, value):
    """An element denotes the list already being displayed, so its repr is `[...]`."""
    count, text = emitter.fresh(), emitter.fresh()
    return ('{let ' + count + '=' + length(value) + ';let mut ' + text + '=String::from("[");'
            'for index in 0..' + count + '{if index!=0{' + text + '.push_str(", ");}'
            + text + '.push_str("[...]");}' + text + ".push(']');" + text + '}')


def comparison(operator, left, right, node):
    from .native_classes import ClassUnsupported

    if not any(isinstance(item.kind, SelfContainer) for item in (left, right)):
        return None
    if not isinstance(operator, (ast.Is, ast.IsNot)):
        raise ClassUnsupported(node, 'comparing self-referential containers needs recursive comparison semantics',
                               proof='recursive container rich comparison')
    same = f'Rc::ptr_eq(&{left.code},&{right.code})' if left.kind == right.kind else 'false'
    return '!(' + same + ')' if isinstance(operator, ast.IsNot) else same
