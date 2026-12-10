"""Typed standard context managers for nullcontext and suppression."""

from dataclasses import dataclass, field

from .native_types import EMPTY, TupleType


@dataclass(frozen=True)
class ManagerType:
    index: int
    record: object = field(compare=False, hash=False, repr=False)
    _native_reference_cloneable = True

    @property
    def _native_kind_tag(self):
        return f'contextlib_manager_{self.index}'

    @property
    def _native_owned_kinds(self):
        from .native_classes import shape

        return (shape(self.record.entry),)

    def rust_type(self, emitter):
        from .native_classes import shape

        return 'Rc<' + emitter.rust_type(shape(self.record.entry)) + '>'


@dataclass
class Manager:
    name: str
    entry: object
    kinds: tuple = ()


class ContextlibAdapter:
    NAMES = frozenset({'nullcontext', 'suppress'})
    TYPES = NAMES

    @staticmethod
    def analyze(model, plan, node, identity, normalized_call, positional, keywords, environment, *, factory):
        from .native_classes import Cell, ClassUnsupported, shape
        from .native_linked_members import MemberCall

        name = identity.name
        if name == 'nullcontext':
            error = _nullcontext_error(positional, keywords)
            if error:
                return MemberCall(factory(EMPTY), error)
            entry = positional[0] if positional else next((value for _, value in keywords), Cell('none'))
            kinds = ()
        else:
            if keywords:
                key = keywords[0][0]
                return MemberCall(factory(EMPTY), f"TypeError: suppress.__init__() got an unexpected keyword argument '{key}'")
            shapes = tuple(shape(value) for value in positional)
            if not model.final and any(_pending(kind) for kind in shapes):
                return MemberCall(model.cell(plan, node))
            kinds = tuple(leaf for kind in shapes for leaf in _exception_leaves(kind))
            if any(not getattr(kind, '_native_exception_class', False) for kind in kinds):
                raise ClassUnsupported(node, 'contextlib.suppress needs statically resolved exception classes or tuples of classes',
                                       proof='typed contextlib suppression classes')
            entry = Cell('none')
        stores = model.__dict__.setdefault('contextlib_managers', {})
        key = (plan.index, id(node), name)
        if key not in stores:
            stores[key] = ManagerType(len(stores), Manager(name, Cell(), kinds))
        kind = stores[key]
        kind.record.kinds = kinds
        model.contribute(kind.record.entry, entry, node)
        return MemberCall(factory(kind))

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native_classes import Expression, shape

        kind = shape(record.result)
        if record.error:
            from .native import _string
            from .native_class_builtins import _error

            return _error(emitter, node, kind, _string(record.error) + '.to_owned()')
        if identity.name == 'nullcontext':
            value = positional[0] if positional else next((value for _, value in keywords), Expression('()', 'none'))
            code = emitter.coerce(value, shape(kind.record.entry), node)
        else:
            code = '()'
        return Expression(f'Rc::new({code})', kind)

    @staticmethod
    def match_type(emitter, node, value, name):
        from .native_unions import project

        return project(value.kind, value.code, lambda kind, _: str(
            isinstance(kind, ManagerType) and kind.record.name == name).lower())


def _nullcontext_error(positional, keywords):
    for key, _ in keywords:
        if key != 'enter_result':
            return f"TypeError: nullcontext.__init__() got an unexpected keyword argument '{key}'"
        if positional:
            return "TypeError: nullcontext.__init__() got multiple values for argument 'enter_result'"
    if len(positional) > 1:
        return f'TypeError: nullcontext.__init__() takes from 1 to 2 positional arguments but {len(positional) + 1} were given'
    return None


def _pending(kind):
    return kind is None or isinstance(kind, TupleType) and any(_pending(part) for part in kind.fields)


def _exception_leaves(kind):
    if isinstance(kind, TupleType):
        for part in kind.fields:
            yield from _exception_leaves(part)
    else:
        yield kind


def enter(manager):
    from .native_classes import Expression, shape

    return Expression(f'(*{manager.code}).clone()', shape(manager.kind.record.entry))


def suppresses(model, error, manager):
    """Match the original native exception class before unwinding further."""
    from .native_exception_handlers import _match, covered_names
    from .native_exception_values import exception_subclass
    from .native_user_exceptions import covered

    classes = manager.record.kinds
    names = set()
    for kind in classes:
        if kind.parent is None:
            names.update(covered_names(kind.name))
        else:
            names.update(candidate.name for candidate in getattr(model, 'user_exceptions', {}).values()
                         if exception_subclass(candidate, kind))
    names = covered(model, names)
    condition = _match(error, names)
    if 'SystemExit' in names and getattr(model, 'native_exit_used', False):
        condition = f'{error}.native_exit.is_some()||{condition}'
    return condition
