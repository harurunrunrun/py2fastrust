"""operator.itemgetter objects (Modules/_operator.c itemgetter_new/itemgetter_call, CPython 3.14).

``itemgetter(i)`` stores its item and returns ``obj[i]`` when called;
``itemgetter(i, j, ...)`` returns the tuple ``(obj[i], obj[j], ...)``. A call
takes exactly one positional argument. Literal integer items have a payload-free
adapter. Other items are captured in typed fields and use the builtin sequence
and mapping subscript protocols.
"""
import ast
from dataclasses import dataclass, field
from sys import maxsize

from .literal_semantics import integer_policy
from .native_types import EMPTY, ListType, TupleSequenceType, TupleType, alternatives


@dataclass(frozen=True)
class ItemGetter:
    index: int
    items: tuple
    keys: tuple = field(default=(), compare=False, hash=False, repr=False)
    key_nodes: tuple = field(default=(), compare=False, hash=False, repr=False)
    _native_item_getter = True
    _native_stored_reference = True
    _native_reference_cloneable = True
    _native_python_type_name = 'operator.itemgetter'

    @property
    def _native_kind_tag(self):
        return 'itemgetter_' + str(self.index)

    @property
    def rust(self):
        return 'Rc<NativeItemGetter' + str(self.index) + '>'

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape
        return tuple(shape(key) for key in self.keys)


@dataclass
class Invocation:
    result: object
    error: str | None = None
    fields: tuple = ()


def is_item_getter(kind):
    return getattr(kind, '_native_item_getter', False)


def _literal(node):
    negative = isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub)
    value = node.operand if negative else node
    if isinstance(value, ast.Constant) and type(value.value) is int:
        return -value.value if negative else value.value
    return None


def create(model, plan, node, positional, keywords, factory):
    """Analyze ``itemgetter(...)``; returns (result cell, error text or None)."""
    from .native_classes import ClassUnsupported
    if keywords:
        return factory(EMPTY), 'TypeError: itemgetter() takes no keyword arguments'
    if not positional:
        return factory(EMPTY), 'TypeError: itemgetter expected 1 argument, got 0'
    if not isinstance(node, ast.Call) or len(node.args) != len(positional) or any(isinstance(item, ast.Starred) for item in node.args):
        raise ClassUnsupported(node, 'itemgetter() with starred keys needs a variable-length callable layout',
                               proof='fixed captured itemgetter arity')
    items = tuple(_literal(item) for item in node.args)
    if None not in items:
        policy = integer_policy({'i64': 64, 'i128': 128, 'bigint': 0}[model.integer])
        items = tuple(policy.normalize(item) for item in items)
    registry = getattr(model, 'item_getters', None)
    if registry is None:
        registry = model.item_getters = {}
    kind = registry.get((plan.index, id(node)))
    if kind is None:
        keys = tuple(model.cell(plan, node, identity=('itemgetter_key', index))
                     for index in range(len(positional))) if None in items else ()
        kind = registry[(plan.index, id(node))] = ItemGetter(len(registry), items, keys, tuple(node.args) if keys else ())
    for captured, value in zip(kind.keys, positional):
        model.contribute(captured, value, node)
    result = factory()
    model.contribute(result, model.cell_for_kind(kind), node)
    return result, None


def emit_create(emitter, node, positional):
    from .native_classes import Expression, shape
    kind = emitter.model.item_getters[(emitter.plan.index, id(node))]
    fields = '' if not kind.keys else '{' + ','.join(
        f'key_{index}:' + emitter.coerce(value, shape(key), node)
        for index, (key, value) in enumerate(zip(kind.keys, positional))) + '}'
    return Expression('Rc::new(NativeItemGetter' + str(kind.index) + fields + ')', kind)


def _plain_dict(kind):
    return getattr(kind, '_native_class_mapping', False) and kind.record.flavor == 'dict'


def _item_kind(model, node, receiver, item):
    from .native_classes import ClassUnsupported, shape
    if isinstance(receiver, (TupleType, ListType, TupleSequenceType)) and not -maxsize - 1 <= item <= maxsize:
        return EMPTY
    if isinstance(receiver, TupleType):
        if -len(receiver.fields) <= item < len(receiver.fields):
            return receiver.fields[item]
        return EMPTY
    if isinstance(receiver, (ListType, TupleSequenceType)):
        return receiver.element
    if receiver == 'range':
        return 'int'
    if _plain_dict(receiver):
        return shape(receiver.record.value)
    raise ClassUnsupported(node, 'calling an itemgetter on this value needs its __getitem__ protocol; tuples, builtin lists, ranges and plain dictionaries are implemented',
                           types=(('receiver', receiver),), proof='itemgetter receiver subscript')


def analyze_call(model, plan, node, kind, positional, keywords):
    from .native_classes import Cell, ClassUnsupported, shape
    result = model.cell(plan, node, identity=('itemgetter_call', kind))
    if keywords:
        error = 'TypeError: itemgetter() takes no keyword arguments'
    elif len(positional) != 1:
        error = 'TypeError: itemgetter expected 1 argument, got ' + str(len(positional))
    else:
        error = None
    if error:
        model.contribute(result, Cell(EMPTY), node)
        return Invocation(result, error)
    receiver = shape(positional[0])
    if receiver is None:
        return Invocation(result)
    if kind.keys:
        from .native_union_sequences import analyze_subscript
        if any(getattr(choice, '_native_class_mapping', False) and not _plain_dict(choice)
               for choice in alternatives(receiver)):
            raise ClassUnsupported(node, 'captured itemgetter keys need the dictionary subclass indexed-read protocol',
                                   proof='captured key mapping semantics')
        values = []
        for index, key in enumerate(kind.keys):
            field = model.cell(plan, node, identity=('itemgetter_result', kind.index, index))
            item = analyze_subscript(model, plan, node, positional[0], key, result=field,
                                     mapping_lookup=lambda record: record.value, index_node=kind.key_nodes[index])
            if item is None:
                if shape(key) is None and not model.final:
                    return Invocation(result)
                raise ClassUnsupported(node, 'calling this itemgetter needs a registered builtin subscript for its captured key',
                                       types=(('receiver', receiver), ('key', shape(key))), proof='captured itemgetter subscript')
            values.append(item)
        if any(shape(value) is EMPTY for value in values):
            model.contribute(result, Cell(EMPTY), node)
        else:
            model.contribute(result, values[0] if len(values) == 1 else Cell('tuple', tuple(values)), node)
        return Invocation(result, fields=tuple(values))
    for choice in alternatives(receiver):
        if choice is None or choice is EMPTY:
            continue
        values = [_item_kind(model, node, choice, item) for item in kind.items]
        cells = [model.cell_for_kind(value) for value in values]
        value = cells[0] if len(cells) == 1 else Cell('tuple', tuple(cells))
        if any(item is EMPTY for item in values) and len(values) > 1:
            value = Cell(EMPTY)
        model.contribute(result, value, node)
    return Invocation(result)


def emit_call(emitter, node, kind, record, callee, positional, keywords, wanted):
    from .native_classes import Expression
    from .native_class_builtins import _error
    from .native_unions import project, union_kind
    from .native import _string
    if record.error:
        return _error(emitter, node, wanted, _string(record.error) + '.to_owned()')
    argument = positional[0]
    if kind.keys:
        from .native_classes import ClassUnsupported, domain, shape
        from .native_union_sequences import emit_subscript
        if any(domain(choice) == 'list' and not emitter.rust_type(choice).startswith('ClassList<')
               for choice in alternatives(argument.kind)):
            raise ClassUnsupported(node, 'captured itemgetter indexing needs a builtin list layout', proof='itemgetter list storage')
        before, owner = emitter.capture(argument)
        parts = []
        for offset, (key, value) in enumerate(zip(kind.keys, record.fields)):
            index = Expression(f'({callee}).key_{offset}.clone()', shape(key))
            field_kind = shape(value)
            selected = emit_subscript(emitter, node, owner, index, field_kind,
                                      mapping_lookup=lambda mapping, item: emitter.model.mappings.emit_get(emitter, node, mapping, item, field_kind),
                                      index_node=kind.key_nodes[offset])
            if field_kind is EMPTY:
                before += ''.join('let _=' + part.code + ';' for part in parts)
                return Expression('{' + before + 'native_empty::<'+emitter.rust_type(wanted)+'>('+selected.code+')}', wanted)
            parts.append(selected)
        produced = parts[0] if len(parts) == 1 else Expression(
            '(' + ''.join(part.code + ',' for part in parts) + ')', TupleType(tuple(part.kind for part in parts)))
        return Expression('{' + before + emitter.coerce(produced, wanted, node) + '}', wanted)

    def one(choice, code, item, holder):
        if choice == 'range' or _plain_dict(choice):
            owner = Expression(holder, choice)
            key = Expression(emitter.literal(item), 'int', item)
            if choice == 'range':
                from .native_range_protocols import emit_item_at
                value = emit_item_at(emitter, node, owner, key)
            else:
                value_kind = _item_kind(emitter.model, node, choice, item)
                value = emitter.model.mappings.emit_get(emitter, node, owner, key, value_kind)
            return value.kind, value.code
        if isinstance(choice, (TupleType, ListType, TupleSequenceType)) and not -maxsize - 1 <= item <= maxsize:
            return None, _error(emitter, node, wanted,
                                _string("IndexError: cannot fit 'int' into an index-sized integer") + '.to_owned()').code
        if isinstance(choice, TupleType):
            count = len(choice.fields)
            if not -count <= item < count:
                return None, emitter.at('Err::<' + emitter.rust_type(wanted) + ',String>("IndexError: tuple index out of range".to_owned())', node)
            position = item % count
            return choice.fields[position], '(' + holder + ').' + str(position) + '.clone()'
        if isinstance(choice, TupleSequenceType):
            borrow, label = '.as_slice()', 'tuple'
        else:
            if not emitter.rust_type(choice).startswith('ClassList<'):
                from .native_classes import ClassUnsupported
                raise ClassUnsupported(node, 'this list uses a specialized storage layout that the itemgetter adapter does not read', proof='itemgetter list storage')
            borrow, label = '.borrow()', 'list'
        values, length, position = emitter.fresh(), emitter.fresh(), emitter.fresh()
        missing = emitter.at('Err::<usize,String>("IndexError: ' + label + ' index out of range".to_owned())', node)
        lookup = ('{let ' + values + '=(' + holder + ')' + borrow + ';let ' + length + '=' + values + '.len() as i128;'
                  + 'let ' + position + ':usize=if (' + str(item) + '_i128)<(-' + length + ')||(' + str(item) + '_i128)>=' + length + '{' + missing + '}'
                  + 'else{((' + str(item) + '_i128)+if (' + str(item) + '_i128)<0{' + length + '}else{0}) as usize};'
                  + values + '[' + position + '].clone()}')
        return choice.element, lookup

    def branch(choice, code):
        holder = emitter.fresh()
        parts = []
        for item in kind.items:
            field, value = one(choice, code, item, holder)
            if field is None:
                before = ''.join('let _=' + part.code + ';' for part in parts)
                return '{let ' + holder + '=(' + code + ').clone();' + before + value + '}'
            parts.append(Expression(value, field))
        if len(parts) == 1:
            produced = parts[0]
        else:
            produced = Expression('(' + ''.join(part.code + ',' for part in parts) + ')', TupleType(tuple(part.kind for part in parts)))
        return '{let ' + holder + '=(' + code + ').clone();' + emitter.coerce(produced, wanted, node) + '}'
    code = project(argument.kind, argument.code, branch) if union_kind(argument.kind) else branch(argument.kind, argument.code)
    return Expression(code, wanted)


def show(emitter,value,node):
    from .native_classes import Expression,shape
    from .native import _string
    kind = value.kind
    if kind.keys:
        before, captured = emitter.capture(value)
        parts = [emitter.show(Expression(captured.code + '.key_' + str(index) + '.clone()',shape(key)),node,True)
                 for index,key in enumerate(kind.keys)]
        return '{' + before + 'format!("operator.itemgetter({})",[' + ','.join(parts) + '].join(", "))}'
    return _string('operator.itemgetter(' + ', '.join(repr(item) for item in kind.items) + ')') + '.to_owned()'


def runtime(model,emitter):
    from .native_classes import ClassUnsupported,shape
    declarations = []
    for kind in sorted(getattr(model, 'item_getters', {}).values(), key=lambda kind: kind.index):
        name = 'struct NativeItemGetter' + str(kind.index)
        if not kind.keys:
            declarations.append(name+';')
            continue
        fields = tuple(shape(key) for key in kind.keys)
        if None in fields:
            raise ClassUnsupported(model.tree, 'a captured itemgetter key remains unresolved', proof='typed itemgetter key storage')
        declarations.append(name+'{'+','.join(f'key_{index}:{emitter.rust_type(field)}' for index,field in enumerate(fields))+'}')
    return '\n'.join(declarations)
