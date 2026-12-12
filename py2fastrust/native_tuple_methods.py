"""tuple.count(x) and tuple.index(x) following tuplecount/tupleindex in Objects/tupleobject.c.

Items are compared in order with ``==``; index reports
``ValueError: tuple.index(x): x not in tuple`` when nothing matches in the
requested slice bounds.
"""
import ast

NAMES = frozenset({'count', 'index'})


def _tuple_kind(kind):
    from .native_types import TupleType, TupleSequenceType, alternatives
    # A union of tuple layouts (for example two runtime-length tuple
    # allocations) dispatches per alternative.
    choices = alternatives(kind)
    return bool(choices) and all(isinstance(choice, (TupleType, TupleSequenceType)) for choice in choices)


def requires_frames(unit, analysis):
    from .native_constraints import MethodValue, TupleValue
    for facts in analysis.scopes.values():
        for call in facts.calls.values():
            for identity in call.identity.alternatives:
                if isinstance(identity, MethodValue) and identity.name in NAMES and not identity.receiver.unknown:
                    if identity.receiver.alternatives and all(isinstance(part, TupleValue) or getattr(part, 'category', None) == 'tuple_sequence'
                                                              for part in identity.receiver.alternatives):
                        return True
    return False


def analyze(model, plan, node, receiver, arguments, keywords):
    from .native_classes import ClassUnsupported, shape
    if node.func.attr not in NAMES or not _tuple_kind(shape(receiver)):
        return None
    limit = 3 if node.func.attr == 'index' else 1
    if keywords or not 1 <= len(arguments) <= limit:
        raise ClassUnsupported(node, f'tuple.{node.func.attr}() needs its runtime signature-error adapter for this call',
                               proof='tuple method argument binding')
    sites = getattr(model, 'tuple_method_sites', None)
    if sites is None:
        sites = model.tuple_method_sites = set()
    sites.add((plan.index, id(node)))
    # tuplecount/tupleindex use PyObject_RichCompareBool: identical objects are equal.
    from .native_float_identity import require
    require(model, plan, node, ('scalar_identity', 'tuple_' + node.func.attr), receiver, arguments[0])
    return model.cell(plan, node, 'int')


def emit(emitter, node, receiver, arguments, wanted):
    from .native_classes import Expression
    from .native_types import TupleType
    from .native import _string
    if (emitter.plan.index, id(node)) not in getattr(emitter.model, 'tuple_method_sites', ()) or not _tuple_kind(receiver.kind):
        return None
    from .native_unions import project, union_kind
    if union_kind(receiver.kind):
        code = project(receiver.kind, receiver.code,
                       lambda kind, text: emit(emitter, node, Expression(text, kind), arguments, wanted).code)
        return Expression(code, wanted)
    before, target = emitter.capture(arguments[0])
    holder = emitter.fresh()
    if isinstance(receiver.kind, TupleType):
        from .native_float_identity import search_equal
        tests = [search_equal(emitter, Expression('(' + holder + ').' + str(index) + '.clone()', field), Expression(target.code + '.clone()', target.kind), node)
                 for index, field in enumerate(receiver.kind.fields)]
    else:
        item = emitter.fresh()
        from .native_float_identity import search_equal
        test = search_equal(emitter, Expression(item + '.clone()', receiver.kind.element), Expression(target.code + '.clone()', target.kind), node)
        tests = None
    count = emitter.fresh()
    if node.func.attr == 'count':
        if tests is not None:
            body = 'let mut ' + count + ':usize=0;' + ''.join('if ' + test + '{' + count + '+=1;}' for test in tests)
        else:
            body = 'let mut ' + count + ':usize=0;for ' + item + ' in ' + holder + '.iter(){if ' + test + '{' + count + '+=1;}}'
        result = 'class_from_usize(' + count + ')'
    else:
        missing = emitter.at('Err::<usize,String>(' + _string('ValueError: tuple.index(x): x not in tuple') + '.to_owned())', node)
        if len(arguments) > 1:
            from .native_sequence_methods import _index_bound
            adapter = emitter.sequence_adapter(node)
            emitter.model.tuple_index_bounds = True
            length = str(len(tests)) + '_usize' if tests is not None else holder + '.as_slice().len()'
            start, stop = emitter.fresh(), emitter.fresh()
            start_value = _index_bound(adapter, arguments[1], None, node)
            stop_value = ('native_sequence_bound(' + length + ',' + _index_bound(adapter, arguments[2], None, node) + ')'
                          if len(arguments) == 3 else length)
            body = f'let {start}=native_sequence_bound({length},{start_value});let {stop}={stop_value};'
            if tests is not None:
                chain = ''.join(f'if {start}<={index}&&{index}<{stop}&&({test}){{{index}}}else ' for index, test in enumerate(tests))
                body += f'let {count}:usize=' + chain + '{' + missing + '};'
            else:
                scan = f'{holder}.as_slice()[{start}..{stop}.max({start})].iter().position(|{item}|{test})'
                body += f'let {count}:usize=match {scan}{{Some(position)=>{start}+position,None=>{missing}}};'
        elif tests is not None:
            chain = ''.join('if ' + test + '{' + str(index) + '}else ' for index, test in enumerate(tests))
            body = 'let ' + count + ':usize=' + chain + '{' + missing + '};'
        else:
            body = ('let ' + count + ':usize=match ' + holder + '.iter().position(|' + item + '|' + test + '){Some(position)=>position,None=>' + missing + '};')
        result = 'class_from_usize(' + count + ')'
    code = '{' + before + 'let ' + holder + '=(' + receiver.code + ').clone();' + body + result + '}'
    return Expression(emitter.coerce(Expression(code, 'int'), wanted, node), wanted)
