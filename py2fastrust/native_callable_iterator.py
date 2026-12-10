"""Typed implementation of the callable-and-sentinel form of builtin iter."""
import ast

from .call_semantics import CallArguments
from .native_types import EMPTY, EmptyType, alternatives
from .references import BuiltinIdentity


EQ = ast.Eq()
NOT_CALLABLE = 'TypeError: iter(v, w): v must be callable'


def requires_frames(analysis):
    for facts in analysis.scopes.values():
        for site, call in facts.calls.items():
            if BuiltinIdentity('iter') not in call.identity.alternatives:
                continue
            term = analysis.graph.expressions.get(site)
            if term is not None and term.operation == 'call' and len(term.operands[1]) == 2:
                return True
    return False


def _callable(model, kind):
    from .native_aot_callables import function_kind
    from .native_class_stdio import CALLABLES
    from .native_classes import InstanceType, domain
    from .native_iterator_methods import IteratorNext
    from .native_mapping_method_callables import callable_kind

    if function_kind(kind) or callable_kind(kind) or kind in CALLABLES or isinstance(kind, IteratorNext):
        return True
    if isinstance(kind, InstanceType):
        from .native_instance_calls import defines_call
        return None if defines_call(model, kind) else False
    if isinstance(kind, EmptyType) or domain(kind) in {
        'none', 'int', 'bool', 'int_bool', 'wide', 'float', 'complex', 'str', 'bytes', 'bytearray',
        'range', 'list', 'tuple', 'tuple_sequence', 'dict', 'set', 'dict_view', 'deque', 'array', 'iterator',
    }:
        return False
    return None


def analyze(model, plan, node, arguments, *, factory):
    from .native_classes import Cell, ClassUnsupported, shape
    from .native_iterator_hints import ABSENT

    callback, sentinel = map(shape, arguments)
    if callback is None or sentinel is None:
        if not model.final:
            return factory()
        raise ClassUnsupported(node, 'iter(callable, sentinel) needs solved callable and sentinel storage',
                               types=(('callable', callback), ('sentinel', sentinel)), proof='callable iterator frame types')
    statuses = [_callable(model, kind) for kind in alternatives(callback)]
    if None in statuses:
        raise ClassUnsupported(node, 'iter(callable, sentinel) needs the zero-argument call protocol of this callable type',
                               types=(('callable', callback),), proof='callable iterator call protocol')
    model.exceptions.require(node)
    if not any(statuses):
        return factory(EMPTY)
    registry = model.iterators
    record = registry._record(plan, node, 'callable_iterator')
    record.adapter = CallableIterator
    record.hint_protocol = ABSENT
    if record.callback is None:
        record.callback = Cell()
    registry._contribute(record.callback, arguments[0], node)
    registry._contribute(record.source, arguments[1], node)
    return factory(record.kind)


def emit(emitter, node, arguments, wanted):
    from .native_class_builtins import _error
    from .native_classes import Expression, shape
    from .native_unions import project

    if isinstance(wanted, EmptyType):
        return _error(emitter, node, wanted, '"' + NOT_CALLABLE + '".to_owned()')
    record = wanted.record
    record.emitted = True
    before, callback = emitter.capture(arguments[0])
    setup, sentinel = emitter.capture(arguments[1])
    choices = alternatives(callback.kind)
    if not all(_callable(emitter.model, choice) for choice in choices):
        valid = project(callback.kind, callback.code, lambda kind, code: str(bool(_callable(emitter.model, kind))).lower())
        failure = _error(emitter, node, 'none', '"' + NOT_CALLABLE + '".to_owned()')
        setup += f'if !({valid}){{{failure.code};}}'
    call = emitter.coerce(callback, shape(record.callback), node)
    value = emitter.coerce(sentinel, shape(record.source), node)
    state = f'ClassIteratorState_{record.index}{{parts:Some(({call},{value}))}}'
    return Expression('{' + before + setup + 'Rc::new(RefCell::new(' + state + '))}', wanted)


class CallableIterator:
    @staticmethod
    def owned(record):
        from .native_classes import shape

        return (shape(record.callback), shape(record.source))

    @staticmethod
    def may_call(registry, record, seen):
        return True

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        from .native_aot_callables import analyze_values
        from .native_classes import Environment, InstanceType, shape
        from .native_class_identity_demand import observe_implicit
        from .native_float_identity import require as require_float_identity
        from .native_source_lengths import analyze_truth

        model = registry.model
        identity = ('callable_iterator_equal', record.index)
        inside = Environment(environment)
        for kind in alternatives(shape(record.callback)):
            if not _callable(model, kind):
                continue
            branch = Environment(environment)
            site = analyze_values(model.callable_cells, plan, node, model.cell_for_kind(kind), CallArguments((), ()),
                                  [], [], branch, identity=('callable_iterator_callback', record.index, kind))
            record.demands[(plan.index, id(node), kind)] = site
            registry._contribute(record.element, site.result, node)
            inside = model.join(inside, branch, node, 'callable_iterator_callback')
        if shape(record.element) is not None and not isinstance(shape(record.element), EmptyType):
            require_float_identity(model, plan, node, ('scalar_identity', identity), record.source, record.element)
            instances = [kind for cell in (record.source, record.element) for kind in alternatives(shape(cell))
                         if isinstance(kind, InstanceType)]
            observe_implicit(model, plan, node, identity, instances, 'callable iterator sentinel identity')
            compared = model.operators.comparison(plan, node, identity, EQ, record.source, record.element, inside)
            if compared is not None:
                analyze_truth(model, plan, node, compared, inside, identity=identity)
        model.replace_environment(environment, model.join(environment, inside, node, 'callable_iterator_pull'))
        return record.element

    @staticmethod
    def fields(emitter, record):
        from .native_classes import shape

        return f'parts:Option<({emitter.rust_type(shape(record.callback))},{emitter.rust_type(shape(record.source))})>'

    @staticmethod
    def show(emitter, value, node, representation):
        return 'format!("<callable_iterator object at 0x{:x}>",Rc::as_ptr(&(' + value.code + '))as usize)'

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_aot_callables import emit_values
        from .native_class_iterators import demand_key
        from .native_classes import ClassUnsupported, Expression, shape
        from .native_exception_values import is_stop
        from .native_iterator_stop_policy import result
        from .native_statement_lifetimes import unbraced_expression
        from .native_unions import project

        record = value.kind.record
        owner = value.code
        wanted = shape(record.element)
        callback, item, sentinel, error = (emitter.fresh() for _ in range(4))
        demand = demand_key(emitter, node)
        label = 'callable_iterator_pull_' + emitter.fresh()

        def invoke(kind, code):
            if not _callable(emitter.model, kind):
                return 'unreachable!("callable validated at iter construction")'
            site = record.demands.get((*demand, kind))
            if site is None:
                raise ClassUnsupported(node, 'this callable iterator has no analyzed zero-argument invocation at the pull site',
                                       proof='callable iterator demand site')
            return emit_values(emitter, node, site, Expression(f'({code}).clone()', kind), [], [], wanted).code

        called = project(shape(record.callback), callback, invoke)
        tested = result(emitter, Expression('Some(' + unbraced_expression(called) + ')', wanted))
        stop = is_stop(emitter, error)
        marker = emitter.iterator_callback_context
        clear = f'{owner}.borrow_mut().parts=None;'
        body = (f"'{label}:{{let Some({callback})={owner}.borrow().parts.as_ref().map(|parts|parts.0.clone())"
                f"else{{break '{label} None;}};let {item}=match {tested}{{Ok(Some(item))=>item,Ok(None)=>unreachable!(),"
                f'Err({error})=>{{if {stop}{{{marker}=false;{clear}break \'{label} None;}}return Err({error});}}}};')
        if isinstance(wanted, EmptyType):
            return Expression(body + 'match ' + item + '{}}', wanted)

        left = Expression(sentinel, shape(record.source))
        right = Expression(item, wanted)
        demand_node = getattr(emitter, 'iterator_demand_node', node)
        equals = _equals(emitter, demand_node, ('callable_iterator_equal', record.index), left, right)
        body += (f"let Some({sentinel})={owner}.borrow().parts.as_ref().map(|parts|parts.1.clone())else{{break '{label} None;}};"
                 f'if {equals}{{{clear}None}}else{{Some({item})}}}}')
        return Expression(body, wanted)


def _equals(emitter, node, identity, left, right):
    from .native_classes import Expression, InstanceType
    from .native_float_identity import scalar_comparison
    from .native_unions import project
    from .native_value_classes import identity_equal

    def pair(a, x, b, y):
        if a == b == 'float':
            return scalar_comparison(emitter, EQ, Expression(x, a), Expression(y, b), node, identity=True) or 'false'
        if a == b and isinstance(a, InstanceType):
            return identity_equal(emitter.model, a, x, y)
        return 'false'

    same = project(left.kind, left.code,
                   lambda a, x: project(right.kind, right.code, lambda b, y: pair(a, x, b, y)))
    first = Expression(left.code + '.clone()', left.kind)
    second = Expression(right.code + '.clone()', right.kind)
    compared = emitter.model.operators.emit_comparison(emitter, node, identity, EQ, first, second)
    if compared is None:
        fallback = emitter.comparison(EQ, first, second, node)
    else:
        before, compared = emitter.capture(compared)
        fallback = '{' + before + emitter.truth(compared, node, identity=identity) + '}'
    return fallback if same == 'false' else '((' + same + ')||(' + fallback + '))'
