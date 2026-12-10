"""Identity keys whose source hash cannot call Python code or change value."""
import ast


def _literal_hash(plan):
    node = plan.node
    args = node.args
    if (node.decorator_list or node.type_params or len(args.posonlyargs + args.args) != 1
            or args.defaults or args.kwonlyargs or args.vararg is not None or args.kwarg is not None):
        return False
    body = node.body
    if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        body = body[1:]
    if len(body) != 1 or not isinstance(body[0], ast.Return):return False
    value = body[0].value
    while isinstance(value, ast.UnaryOp) and isinstance(value.op, (ast.UAdd, ast.USub)):
        value = value.operand
    return isinstance(value, ast.Constant) and type(value.value) in {int, bool}


def object_key(kind):
    from .native_classes import InstanceType
    return isinstance(kind, InstanceType)


def prove(model, record, kind, node):
    """A native identity index is equivalent only for a pure stable source hash."""
    from .native_classes import ClassUnsupported
    from .native_source_lengths import member

    if not object_key(kind):return False
    from .native_dataclasses import record_of_kind
    dataclass = record_of_kind(model, kind)
    if dataclass is not None:
        if not dataclass.frozen:return False
        raise ClassUnsupported(node, 'a frozen dataclass key needs generated field hashing and equality',
                               types=(('key', kind),), proof='frozen dataclass key hashing')
    if record.flavor not in {'dict', 'set'}:
        raise ClassUnsupported(node, 'this container requires a source-instance hash/equality adapter beyond ordinary dict and set identity keys',
                               types=(('key', kind),), proof='ordinary dict and set source identity keys')
    owner = model.classes[kind.name]
    namespace = getattr(model, 'class_namespaces', None)
    equality = namespace.lookup(owner, '__eq__') if namespace is not None else None
    if equality is not None or '__eq__' in owner.methods or owner.node.bases and owner.base is None:
        raise ClassUnsupported(node, 'this source instance can override key equality or be unhashable; identity keys require stable default object equality',
                               types=(('key', kind),), proof='default object key equality')
    if namespace is None:
        hashing = owner.methods.get('__hash__')
    else:
        selected = member(model, kind, ('__hash__',), node)
        hashing = selected.plan if selected is not None else None
    if hashing is not None and record.flavor == 'set':
        raise ClassUnsupported(node, 'source-instance set elements require the default object hash; this __hash__ override needs a source hash adapter',
                               types=(('key', kind),), proof='default object set hash')
    if hashing is not None and not _literal_hash(hashing):
        raise ClassUnsupported(node, 'this source __hash__ can execute code or return a varying value; dictionary keys require the default hash or a constant integer method',
                               types=(('key', kind),), proof='pure stable source hash')
    return True


def observe(model, record, kind):
    from .native_class_identity_demand import observe_implicit
    if record.flavor == 'dict':
        observe_implicit(model, record.plan, record.node, ('source_dict_key', record.index), (kind,), 'source dictionary keys retain object identity')
    else:
        observe_implicit(model, record.plan, record.node, ('source_set_key', record.index), (kind,), 'source set elements retain object identity')
