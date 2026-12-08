"""The builtin ``callable`` decided from each value's static carrier.

Functions, bound methods, class objects and exception classes are
callable; source instances are callable when their class or a base defines
``__call__``. Plain data carriers are not callable. Unions are decided per
alternative at run time. The argument is still evaluated for its effects.
"""
import ast

CALLABLE = frozenset({'function', 'exception_class', 'builtin_type', 'type'})
DATA = frozenset({'int', 'bool', 'int_bool', 'wide', 'float', 'complex', 'str', 'bytes', 'bytearray', 'array', 'none',
                  'list', 'tuple', 'tuple_sequence', 'dict', 'set', 'frozenset', 'range', 'dict_view', 'iterator', 'generator',
                  'exception_value', 'deque', 'slice', 'globals_dict', 'defaultdict', 'counter'})


def _sites(model):
    if not hasattr(model, 'builtin_callable_sites'):model.builtin_callable_sites = set()
    return model.builtin_callable_sites


def decide(model, kind):
    """True/False when the carrier decides callable(), else None."""
    from .native_classes import domain
    from .native_instance_calls import defines_slot
    from .native_module_linking import ClassReferenceType
    if isinstance(kind, ClassReferenceType):return True
    tag = domain(kind)
    if tag in CALLABLE:return True
    if tag == 'object':return defines_slot(model, kind, '__call__')
    if isinstance(tag, str) and tag in DATA:return False
    return None


def analyze(model, plan, node, environment):
    from .native_classes import ClassUnsupported, shape
    from .native_types import alternatives
    from .native_unions import union_kind
    from .references import BuiltinIdentity
    function = node.func
    if not isinstance(function, ast.Name) or model.builtin_identity(plan, function, environment) != BuiltinIdentity('callable'):return None
    if node.keywords or len(node.args) != 1 or isinstance(node.args[0], ast.Starred):
        raise ClassUnsupported(node, 'callable() takes exactly one positional argument; other call shapes need the TypeError path', proof='callable signature')
    kind = shape(model.expression(plan, node.args[0], environment))
    if kind is None:
        if not model.final:return model.cell(plan, node)
    else:
        options = alternatives(kind) if union_kind(kind) else (kind,)
        if all(decide(model, option) is not None for option in options):
            _sites(model).add((plan.index, id(node)))
            return model.cell(plan, node, 'bool')
        if not model.final:return model.cell(plan, node)
    raise ClassUnsupported(node.args[0], 'callable() is decided from the static carrier; this value kind has no callable classification', types=(('argument 1', kind),), proof='callable argument carrier')


def emit(emitter, node):
    from .native_classes import Expression
    from .native_unions import project, union_kind
    if (emitter.plan.index, id(node)) not in _sites(emitter.model):return None
    before, value = emitter.capture(emitter.expression(node.args[0]))
    if union_kind(value.kind):
        result = project(value.kind, value.code, lambda kind, code: str(decide(emitter.model, kind)).lower())
    else:
        result = '{let _=&(' + value.code + ');' + str(decide(emitter.model, value.kind)).lower() + '}'
    return Expression('{' + before + result + '}', 'bool')
