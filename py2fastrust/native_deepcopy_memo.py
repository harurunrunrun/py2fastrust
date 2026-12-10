"""Private typed dictionary layouts for explicitly shared deepcopy memos."""

import ast

from .call_semantics import CallBindingError, FunctionSignature


SIGNATURE = FunctionSignature.declaration(('x','memo'),default_names=('memo',))


def bind(node, positional, keywords):
    from .native_classes import ClassUnsupported

    try:
        return SIGNATURE.bind(positional,keywords,{'memo':None}).by_name
    except CallBindingError as error:
        raise ClassUnsupported(node,'copy.deepcopy() needs its x and optional memo argument binding: '+str(error),
                               proof='copy.deepcopy argument binding') from None


def remember(model, plan, node, invocation, value, identity):
    from .native_class_mappings import mapping_kind
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives

    kind = shape(value)
    if kind is None and not model.final:
        return False
    choices = alternatives(kind)
    for choice in choices:
        if choice == 'none':
            continue
        if not mapping_kind(choice) or choice.record.flavor != 'dict':
            raise ClassUnsupported(node,'copy.deepcopy() memo needs a builtin dictionary or None; custom memo lookup and mutation are unsupported',
                                   types=(('memo',kind),),proof='builtin deepcopy memo object')
    if invocation.expanded:
        raise ClassUnsupported(node,'a shared deepcopy memo needs an explicit positional or keyword argument',
                               proof='resolved memo argument position')
    parameter = SIGNATURE.plan(invocation).sources[1]
    argument = invocation.evaluation_order[parameter.index].expression
    model.__dict__.setdefault('deepcopy_memo_sites',{})[(plan.index,id(node))] = (node,argument,identity,choices)
    return True


def supported_source(kind):
    from .native_arrays import ArrayType
    from .native_types import EmptyType, ListType, NamedTupleType, TupleSequenceType, TupleType, alternatives, immutable

    parts = alternatives(kind)
    if len(parts)>1:
        return all(supported_source(part) for part in parts)
    if isinstance(kind,(ArrayType,EmptyType)):
        return True
    if isinstance(kind,(ListType,TupleSequenceType)):
        return supported_source(kind.element)
    if isinstance(kind,NamedTupleType):
        return False
    if isinstance(kind,TupleType):
        return immutable(kind)
    return kind in {'none','int','wide','bool','int_bool','float','str','bytes','complex'}


def prepare(model):
    """Use the memo layout only after proving that no operation reads its entries."""
    from .native_class_mappings import mapping_kind
    from .native_classes import ClassUnsupported, shape
    from .native_types import EmptyType, alternatives

    sites = getattr(model,'deepcopy_memo_sites',{})
    if not sites:
        return
    ids = set()
    memo_arguments = set()
    for (plan,_),(call,operand,identity,choices) in sites.items():
        callable_ = model.records.get((plan,id(call.func)))
        resolved = shape(callable_) if callable_ is not None else None
        if getattr(resolved,'targets',()) != (identity,):
            raise ClassUnsupported(call,'shared deepcopy memo storage requires a proved canonical copy.deepcopy call',
                                   proof='exclusive memo argument consumer')
        for choice in choices:
            if not mapping_kind(choice):
                continue
            record = choice.record
            declaration = record.node
            empty_literal = isinstance(declaration,ast.Dict) and not declaration.keys
            empty_constructor = (record.operation=='constructor' and isinstance(declaration,ast.Call)
                                 and not declaration.args and not declaration.keywords)
            if (not (empty_literal or empty_constructor)
                    or not all(isinstance(shape(field),EmptyType) for field in (record.key,record.value))):
                raise ClassUnsupported(operand,'copy.deepcopy() memo must be an empty builtin dictionary with no manually assigned entries; user memo entries need their Python object and keep-alive protocol',
                                       proof='private initially empty deepcopy memo')
            ids.add(record.index)
        memo_arguments.add((plan,id(operand)))

    nodes = {id(node):node for node in model.iter_nodes()}
    parents = model.unit.parents

    def admitted(plan, node):
        if (plan,id(node)) in memo_arguments:
            return True
        if isinstance(node,ast.Name) and isinstance(node.ctx,(ast.Store,ast.Del)):
            return True
        parent = parents.get(id(node))
        if isinstance(parent,ast.Assign) and parent.value is node:
            return all(isinstance(target,ast.Name) for target in parent.targets)
        if isinstance(parent,(ast.AnnAssign,ast.NamedExpr)) and parent.value is node:
            return isinstance(parent.target,ast.Name) and (
                isinstance(parent,ast.AnnAssign) or admitted(plan,parent))
        if isinstance(parent,ast.IfExp) and node in (parent.body,parent.orelse):
            return admitted(plan,parent)
        if isinstance(parent,ast.Attribute) and parent.attr=='clear':
            call = parents.get(id(parent))
            return isinstance(call,ast.Call) and call.func is parent and not call.args and not call.keywords
        return False

    for (plan,node_id),value in model.records.items():
        if not any(mapping_kind(part) and part.index in ids for part in alternatives(shape(value))):
            continue
        node = nodes.get(node_id)
        if node is not None and isinstance(node,ast.expr) and not admitted(plan,node):
            raise ClassUnsupported(node,'this deepcopy memo is observed outside the supported shared memo protocol; entry reads, iteration and arbitrary calls require a regular Python memo dictionary',
                                   proof='exclusive deepcopy memo use')
    model.deepcopy_memo_layouts = ids


def emit(emitter, node, source, value):
    from .native_classes import Expression
    from .native_copy_module import _deep
    from .native_types import immutable
    from .native_unions import project

    if immutable(source.kind):
        return Expression(f'{{let _=&({value.code});({source.code}).clone()}}',source.kind)
    before, owner = emitter.capture(value)

    def copy(kind, code):
        entries = emitter.fresh()
        result = emitter.fresh()
        if kind == 'none':
            setup = f'let _=&({code});let mut {entries}=NativeDeepcopyMemo::new();'
        else:
            setup = f'let mut {entries}=({code}).borrow_mut();'
        nested = _deep(emitter,node,source.kind,source.code,entries,retain=True)
        return '{'+setup+f'let {result}={nested};{result}'+'}'

    code = project(owner.kind,owner.code,copy)
    return Expression('{'+before+f'let _=&{owner.code};'+code+'}',source.kind)


RUNTIME = r'''
struct NativeDeepcopyMemoEntry {
    _original: Box<dyn std::any::Any>,
    copy: Box<dyn std::any::Any>,
}
struct NativeDeepcopyMemo {
    entries: std::collections::HashMap<usize, NativeDeepcopyMemoEntry>,
}
impl NativeDeepcopyMemo {
    fn new() -> Self {
        Self { entries: std::collections::HashMap::new() }
    }
    fn clear(&mut self) {
        self.entries.clear();
    }
    fn get(&self, key: &usize) -> Option<&Box<dyn std::any::Any>> {
        self.entries.get(key).map(|entry| &entry.copy)
    }
    fn try_reserve(&mut self, count: usize) -> Result<(), std::collections::TryReserveError> {
        self.entries.try_reserve(count)
    }
    fn remember<T: 'static>(&mut self, key: usize, original: T, copy: T) {
        self.entries.insert(key, NativeDeepcopyMemoEntry { _original: Box::new(original), copy: Box::new(copy) });
    }
}
'''
