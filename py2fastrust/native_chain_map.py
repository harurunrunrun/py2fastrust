"""Native ordered lookup over retained builtin dictionary layers."""
from dataclasses import dataclass

from .native_class_mappings import mapping_kind
from .native_types import alternatives


@dataclass(frozen=True)
class ChainMapType:
    layers: tuple

    _native_reference_cloneable = True

    @property
    def _native_kind_tag(self):
        return 'chain_map_' + '_'.join(str(layer.index) for layer in self.layers)

    @property
    def _native_owned_kinds(self):
        return self.layers

    def rust_type(self, emitter):
        return 'Rc<(' + ''.join(emitter.rust_type(layer) + ',' for layer in self.layers) + ')>'


def analyze_constructor(model, plan, node, positional, keywords, factory):
    from .native_classes import ClassUnsupported, shape
    from .native_linked_members import MemberCall

    if keywords:
        return MemberCall(factory('none'), f"TypeError: ChainMap.__init__() got an unexpected keyword argument '{keywords[0][0]}'")
    layers = tuple(shape(item) for item in positional)
    if None in layers and not model.final:
        return MemberCall(model.cell(plan, node))
    if any(not mapping_kind(layer) or layer.record.flavor not in {'dict', 'OrderedDict'} for layer in layers):
        raise ClassUnsupported(node, 'ChainMap needs builtin dict or OrderedDict layers with native hash keys',
                               types=tuple((f'layer {i + 1}', layer) for i, layer in enumerate(layers)),
                               proof='resolved builtin mapping layer protocols')
    if not layers:
        layers = (model.mappings.record(plan, node, 'dict', identity='chain_map_empty').kind,)
    return MemberCall(factory(ChainMapType(layers)))


def emit_constructor(emitter, node, record, positional):
    from .native_classes import Expression, shape

    kind = shape(record.result)
    if record.error:
        from .native import _string
        from .native_class_builtins import _error
        return _error(emitter, node, kind, _string(record.error) + '.to_owned()')
    values = [item.code for item in positional]
    if not values:
        values.append(emitter.model.mappings._new(emitter, kind.layers[0].record))
    return Expression('Rc::new((' + ''.join(value + ',' for value in values) + '))', kind)


def analyze_item(model, plan, node, owner, default=None):
    from .native_classes import ClassUnsupported, shape

    kinds = alternatives(shape(owner))
    if not any(isinstance(kind, ChainMapType) for kind in kinds):
        return None
    if any(not isinstance(kind, ChainMapType) for kind in kinds):
        raise ClassUnsupported(node, 'ChainMap indexing with a mixed non-ChainMap receiver is unsupported',
                               proof='resolved ChainMap layer layout')
    result = model.cell(plan, node)
    for kind in kinds:
        for layer in kind.layers:
            model.contribute(result, layer.record.value, node)
    if default is not None:
        model.contribute(result, default, node)
    return model.remember(plan, node, result)


def emit_item(emitter, node, owner, key, wanted, default=None):
    from .native_classes import Expression
    from .native_unions import project, union_kind

    if union_kind(owner.kind):
        if all(isinstance(kind, ChainMapType) for kind in alternatives(owner.kind)):
            def branch(kind, code):
                return emit_item(emitter, node, Expression(code, kind), key, wanted, default).code
            return Expression(project(owner.kind, owner.code, branch), wanted)
        return None
    if not isinstance(owner.kind, ChainMapType):
        return None
    result = default
    for index, layer in reversed(tuple(enumerate(owner.kind.layers))):
        layer_value = Expression(f'({owner.code}).{index}', layer)
        result = emitter.model.mappings.emit_get(emitter, node, layer_value, key, wanted, result)
    return result

def analyze_method(model, plan, node, owner, arguments, keywords):
    from .native_classes import ClassUnsupported, shape

    if not any(isinstance(kind, ChainMapType) for kind in alternatives(shape(owner))):
        return None
    name = node.func.attr
    if name != 'get':
        raise ClassUnsupported(node, f'ChainMap.{name} has no typed layered mapping implementation',
                               proof='supported ChainMap method protocol')
    if keywords or not 1 <= len(arguments) <= 2:
        raise ClassUnsupported(node, 'ChainMap.get argument binding requires one or two positional arguments',
                               proof='supported ChainMap.get argument protocol')
    default = arguments[1] if len(arguments) == 2 else model.cell_for_kind('none')
    return analyze_item(model, plan, node, owner, default)


def emit_method(emitter, node, owner, arguments, wanted):
    from .native_classes import Expression

    if not any(isinstance(kind, ChainMapType) for kind in alternatives(owner.kind)):
        return None
    default = arguments[1] if len(arguments) == 2 else Expression('()', 'none')
    return emit_item(emitter, node, owner, arguments[0], wanted, default)


def truth(value):
    return '||'.join(f'!({value.code}).{i}.borrow().is_empty()' for i, _ in enumerate(value.kind.layers))
