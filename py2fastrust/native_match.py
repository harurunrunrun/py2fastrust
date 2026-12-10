"""Typed native lowering for Python match statements.

The subject is evaluated once. Cases are tried in order: a value pattern
compares with ==, a singleton pattern with ``is``, a capture binds the matched
value, and an or-pattern tries its alternatives left to right. A sequence
pattern (Python/ceval.c MATCH_SEQUENCE, CPython 3.14) matches a list or tuple,
never str/bytes or non-sequence values; it checks the length (exactly, or at
least the fixed part with one star) and then its subpatterns left to right.
Each reached sequence unpacks its current items before its children, except
for a wildcard star, which reads each tested item when reached. A star capture
binds a new list of the middle items. Names are bound only after
the whole pattern matched, and a capture made before a failing guard stays
bound, as in CPython. Native dictionary and source class extraction use the
same ordered test and deferred capture machinery.
"""
import ast


def _unsupported(node, what):
    from .native_classes import ClassUnsupported
    return ClassUnsupported(node, what + ' patterns need structural extraction and binding commits that are not implemented; value, singleton, capture, wildcard, or- and sequence patterns are',
                            operation='match pattern', proof='native structural pattern matching')


def _check(pattern):
    if isinstance(pattern, (ast.MatchValue, ast.MatchSingleton)):
        return
    if isinstance(pattern, ast.MatchAs):
        if pattern.pattern is not None:
            _check(pattern.pattern)
        return
    if isinstance(pattern, (ast.MatchOr, ast.MatchSequence, ast.MatchMapping, ast.MatchClass)):
        for alternative in pattern.patterns:
            if not isinstance(alternative, ast.MatchStar):
                _check(alternative)
        if isinstance(pattern, ast.MatchClass):
            for keyword in pattern.kwd_patterns:
                _check(keyword)
        return
    raise _unsupported(pattern, type(pattern).__name__.replace('Match', '').lower() or 'these')


def requires_frames(unit):
    return any(isinstance(node, ast.Match) for node in ast.walk(unit.tree))


_NEVER_SEQUENCE = frozenset({'int', 'bool', 'int_bool', 'float', 'none', 'str', 'bytes', 'complex'})


def _layout(model, pattern, kind):
    """(item kinds, star list kind or None) when ``pattern`` can match ``kind``; None when it never can."""
    from .native_classes import InstanceType
    from .native_types import EMPTY, ListType, TupleSequenceType, TupleType, alternatives, union_type
    if kind is None:return None
    if len(alternatives(kind)) > 1:
        # Union subjects are matched per alternative (see _visit and emit).
        raise _unsupported(pattern, 'sequence patterns on a nested value of union type; this sequence')
    star = next((index for index, item in enumerate(pattern.patterns) if isinstance(item, ast.MatchStar)), None)
    fixed = len(pattern.patterns) - (star is not None)
    if isinstance(kind, TupleType):
        count = len(kind.fields)
        if count < fixed or star is None and count != fixed:return None
        if star is None:return list(kind.fields), None
        after = fixed - star
        rest = kind.fields[star:count - after]
        rest_kind = None
        if pattern.patterns[star].name is not None:
            rest_kind = ListType(union_type(*rest) if rest else EMPTY)
        return list(kind.fields[:star]) + list(kind.fields[count - after:]), rest_kind
    if isinstance(kind, (ListType, TupleSequenceType)):
        return [kind.element] * fixed, ListType(kind.element)
    from .native_classes import domain
    if domain(kind) == 'range':
        return ['int'] * fixed, ListType('int')
    if kind in _NEVER_SEQUENCE or isinstance(kind, InstanceType) or getattr(kind, '_native_class_mapping', False):
        return None
    raise _unsupported(pattern, 'sequence patterns on this value type; this sequence')


def _visit(model, plan, pattern, kind, subject, attempt, captures, top):
    """Analyze value expressions and bind captures of ``pattern`` matched against ``kind``."""
    if isinstance(pattern, ast.MatchValue):
        from .native_classes import shape
        right = model.expression(plan, pattern.value, attempt)
        if model.operators._has_comparison(kind) or model.operators._has_comparison(shape(right)):
            left = subject if top else model.cell_for_kind(kind)
            site = ('match_value', kind)
            result = model.operators.comparison(plan, pattern, site, ast.Eq(), left, right, attempt)
            if result is not None:
                from .native_source_lengths import analyze_truth
                analyze_truth(model, plan, pattern, result, attempt, identity=site)
                model.exceptions.require(pattern)
    elif isinstance(pattern, ast.MatchAs):
        if pattern.pattern is not None:
            _visit(model, plan, pattern.pattern, kind, subject, attempt, captures, top)
        if pattern.name is not None:
            cell = subject if top else model.cell_for_kind(kind)
            captures[model.resolved_name(plan, pattern)] = (pattern, cell)
    elif isinstance(pattern, ast.MatchOr):
        from .native_classes import Cell
        merged = {}
        model.__dict__.setdefault('native_match_or', {})[(plan.index, id(pattern))] = merged
        remaining = attempt
        matched = None
        for alternative in pattern.patterns:
            branch = type(attempt)(remaining)
            choices = {}
            _visit(model, plan, alternative, kind, subject, branch, choices, top)
            for name, (target, cell) in choices.items():
                _, storage = merged.setdefault(name, (target, Cell()))
                model.contribute(storage, cell, target)
            matched = model.join(matched, branch, pattern, 'match_or_hit')
            remaining = model.join(remaining, branch, pattern, 'match_or_fail')
        model.replace_environment(attempt, matched)
        captures.update(merged)
    elif isinstance(pattern, ast.MatchSequence) and top and len(_alternatives(kind)) > 1:
        from .native_classes import Cell
        merged = {}
        for choice in _alternatives(kind):
            projected = {}
            _visit(model, plan, pattern, choice, subject, attempt, projected, False)
            for name, (target, cell) in projected.items():
                _, storage = merged.setdefault(name, (target, Cell()))
                model.contribute(storage, cell, target)
        captures.update(merged)
    elif isinstance(pattern, ast.MatchSequence):
        layout = _layout(model, pattern, kind)
        if layout is None:
            # The pattern never matches this value; its subpatterns are never tried.
            return
        kinds, rest = layout
        position = 0
        for item in pattern.patterns:
            if isinstance(item, ast.MatchStar):
                if item.name is not None:
                    from .native_classes import Cell
                    capture = model.cell(plan, item, 'list', (Cell(),))
                    model.contribute(capture.root().args[0], model.cell_for_kind(rest.element), item)
                    captures[model.resolved_name(plan, item)] = (item, capture)
                continue
            _visit(model, plan, item, kinds[position], subject, attempt, captures, False)
            position += 1
    elif isinstance(pattern, (ast.MatchMapping, ast.MatchClass)):
        from .native_match_structural import analyze
        for child, cell in analyze(model, plan, pattern, kind, attempt):
            from .native_classes import shape
            _visit(model, plan, child, shape(cell), cell, attempt, captures, False)


def _alternatives(kind):
    from .native_types import alternatives
    return alternatives(kind) if kind is not None else ()


def _irrefutable(pattern):
    if isinstance(pattern, ast.MatchAs):
        return pattern.pattern is None or _irrefutable(pattern.pattern)
    return isinstance(pattern, ast.MatchOr) and any(map(_irrefutable, pattern.patterns))


def analyze(model, plan, node, environment):
    from .native_classes import Environment, shape
    subject = model.expression(plan, node.subject, environment)
    sites = getattr(model, 'native_match_sites', None)
    if sites is None:
        sites = model.native_match_sites = {}
    sites[(plan.index, id(node))] = subject
    if any(isinstance(item, (ast.MatchSequence, ast.MatchMapping, ast.MatchClass))
           for case in node.cases for item in ast.walk(case.pattern)) and shape(subject) is None:
        if not model.final:
            from .native_guard_flow import AnalysisPending
            raise AnalysisPending()
    current = Environment(environment)
    outcome = None
    for case in node.cases:
        _check(case.pattern)
        attempt = Environment(current)
        captures = {}
        _visit(model, plan, case.pattern, shape(subject), subject, attempt, captures, True)
        for target, cell in captures.values():
            model.bind_name(plan, target, cell, attempt)
        if case.guard is not None:
            model.condition(plan, case.guard, attempt)
        finished = model.block(plan, case.body, Environment(attempt))
        outcome = model.join(outcome, finished, node, 'match_case_exit')
        if _irrefutable(case.pattern):
            if case.guard is None:
                return outcome
            # Only guard failure can reach the next case. Captures already exist.
            current = attempt
        else:
            # Include both non-match and guard-failure paths.
            current = model.join(current, attempt, node, 'match_case_fallthrough')
    return model.join(outcome, current, node, 'match_exit')


def _items(emitter, pattern, value, *, checked_index=False):
    """(length test, item expression factory, star expression factory) for a list or tuple value."""
    from .native_classes import Expression
    from .native_types import ListType, TupleSequenceType, TupleType
    kind = value.kind
    star = next((index for index, item in enumerate(pattern.patterns) if isinstance(item, ast.MatchStar)), None)
    fixed = len(pattern.patterns) - (star is not None)
    if isinstance(kind, TupleType):
        count = len(kind.fields)
        after = fixed - (star if star is not None else fixed)
        def item(position):
            index = position if star is None or position < star else count - (fixed - position)
            return Expression('(' + value.code + ').' + str(index) + '.clone()', kind.fields[index])
        def rest(element):
            values = [emitter.coerce(Expression(f'({value.code}).{index}.clone()', kind.fields[index]), element, pattern)
                      for index in range(star, count - after)]
            return 'class_list(vec![' + ','.join(values) + '])'
        return 'true', item, rest
    from .native_classes import domain
    if domain(kind) == 'range':
        from .native_range_protocols import require
        require(emitter.model)
        length = emitter.at('class_range_len(&(' + value.code + '))', pattern)
        held = emitter.fresh()
        size = '{let ' + held + '=' + length + ';' + held + '}'
        test = 'true' if star is not None and fixed == 0 else size + ('==' if star is None else '>=') + str(fixed)
        def item(position):
            index = str(position) if star is None or position < star else size + '-' + str(fixed - position)
            return Expression('class_range_item(&(' + value.code + '),' + index + ')', 'int')
        def rest(element):
            index = emitter.fresh()
            raw = Expression('class_range_item(&(' + value.code + '),' + index + ')', 'int')
            mapped = emitter.coerce(raw, element, pattern)
            return ('class_list((' + str(star) + '..' + size + '-' + str(fixed - star) + ').map(|' + index + '|' + mapped + ').collect())')
        return test, item, rest
    if isinstance(kind, ListType):
        if not emitter.rust_type(kind).startswith('ClassList<'):
            raise _unsupported(pattern, 'sequence patterns on this specialized list storage; this sequence')
        borrow = '.borrow()'
    else:
        borrow = '.as_slice()'
    length = '(' + value.code + ')' + borrow + '.len()'
    # A star-only pattern matches every length (no always-true usize comparison).
    test = 'true' if star is not None and fixed == 0 else length + ('==' if star is None else '>=') + str(fixed)
    def item(position):
        if checked_index:
            # CPython's wildcard-star path subscribes the mutable list after
            # earlier patterns have run. A suffix index uses its current size.
            view = emitter.fresh()
            if position < star:
                lookup = f'{view}.get({position})'
            else:
                size, offset = emitter.fresh(), fixed - position
                lookup = (f'{{let {size}={view}.len();{size}.checked_sub({offset}usize)'
                          f'.or_else(||{size}.checked_sub({offset}usize-{size}))'
                          f'.and_then(|index|{view}.get(index))}}')
            result = (f'{{let {view}=({value.code}).borrow();{lookup}.cloned()'
                      '.ok_or_else(||"IndexError: list index out of range".to_owned())}')
            return Expression(emitter.at(result, pattern), kind.element)
        if star is None or position < star:
            index = str(position)
        else:
            index = length + '-' + str(fixed - position)
        return Expression('(' + value.code + ')' + borrow + '[' + index + '].clone()', kind.element)
    def rest(element):
        middle = '(' + value.code + ')' + borrow + '[' + str(star) + '..' + length + '-' + str(fixed - star) + ']'
        if element == kind.element:
            return 'class_list(' + middle + '.to_vec())'
        member = emitter.fresh()
        mapped = emitter.coerce(Expression(member, kind.element), element, pattern)
        return 'class_list(' + middle + '.iter().cloned().map(|' + member + '|' + mapped + ').collect())'
    return test, item, rest


def _callback_free_kind(kind):
    from .native_types import EMPTY, ListType, TupleSequenceType, TupleType, alternatives
    if isinstance(kind, (ListType, TupleSequenceType)):
        return _callback_free_kind(kind.element)
    if isinstance(kind, TupleType):
        return all(_callback_free_kind(field) for field in kind.fields)
    return all(choice == EMPTY or choice in _NEVER_SEQUENCE or choice in {'range', 'wide'}
               for choice in alternatives(kind))


def _may_call_user_code(pattern, kind):
    return any(isinstance(sub, ast.MatchValue)
               and (isinstance(sub.value, ast.Attribute) or not _callback_free_kind(kind))
               for sub in ast.walk(pattern))


def _test(emitter, steps, binds):
    """Build a test whose temporary values stay live until capture stores."""
    if not any(is_statement for is_statement, _ in steps):
        return '(' + '&&'.join(code for _, code in steps) + ')' if steps else 'true', binds
    label = "'" + emitter.fresh()
    code = ''.join(code if is_statement else 'if !(' + code + '){break ' + label + ' false;}'
                   for is_statement, code in steps)
    return label + ':{' + code + ''.join(binds) + 'true}', []


def _match(emitter, pattern, value, steps, bind):
    """Append ordered extraction and test steps, and the final capture stores."""
    from .native_classes import Expression
    from .native_types import ListType
    if isinstance(pattern, ast.MatchValue):
        before, constant = emitter.capture(emitter.expression(pattern.value))
        left = Expression(value.code + '.clone()', value.kind)
        site = ('match_value', value.kind)
        compared = emitter.model.operators.emit_comparison(emitter, pattern, site, ast.Eq(), left, constant)
        if compared is None:
            comparison = emitter.comparison(ast.Eq(), left, constant, pattern)
        else:
            setup, result = emitter.capture(compared)
            comparison = setup + emitter.truth(result, pattern, identity=site)
        steps.append((False, '{' + before + comparison + '}'))
        return
    if isinstance(pattern, ast.MatchSingleton):
        constant = {None: Expression('()', 'none'), True: Expression('true', 'bool'), False: Expression('false', 'bool')}[pattern.value]
        steps.append((False, emitter.comparison(ast.Is(), Expression(value.code + '.clone()', value.kind), constant, pattern)))
        return
    if isinstance(pattern, ast.MatchAs):
        if pattern.pattern is not None:
            _match(emitter, pattern.pattern, value, steps, bind)
        if pattern.name is not None:
            bind(pattern, Expression('(' + value.code + ').clone()', value.kind))
        return
    if isinstance(pattern, ast.MatchOr):
        from .native_classes import shape
        merged = emitter.model.native_match_or[(emitter.plan.index, id(pattern))]
        slots = [(name, target, shape(cell), emitter.fresh()) for name, (target, cell) in merged.items()]
        if not slots:
            alternatives = []
            for alternative in pattern.patterns:
                branch = []
                _match(emitter, alternative, value, branch, lambda target, captured: None)
                test, _ = _test(emitter, branch, [])
                alternatives.append('(' + test + ')')
            steps.append((False, '(' + '||'.join(alternatives) + ')'))
            return
        success = "'" + emitter.fresh()
        output = emitter.fresh()
        alternatives = []
        for alternative in pattern.patterns:
            branch = []
            captures = {}
            def stage(target, captured):
                captures[emitter.model.resolved_name(emitter.plan, target)] = captured
            _match(emitter, alternative, value, branch, stage)
            failure = "'" + emitter.fresh()
            code = ''.join(part if statement else f'if !({part}){{break {failure};}}'
                           for statement, part in branch)
            if all(name in captures for name, *_ in slots):
                payload = ''.join(emitter.coerce(captures[name], kind, target) + ','
                                  for name, target, kind, _ in slots)
                code += f'break {success} Some(({payload}));'
            if any(not statement for statement, _ in branch):
                alternatives.append(f'{failure}:{{{code}}}')
            else:
                alternatives.append(f'if true{{{code}}}')
        steps.append((True, 'let ' + output + '=' + success + ':{' + ''.join(alternatives) + 'None};'))
        steps.append((False, output + '.is_some()'))
        names = ''.join(name + ',' for *_, name in slots)
        steps.append((True, f'let ({names})={output}.unwrap();'))
        for _, target, kind, name in slots:
            bind(target, Expression(name, kind))
        return
    if isinstance(pattern, ast.MatchSequence):
        layout = _layout(emitter.model, pattern, value.kind)
        if layout is None:
            steps.append((False, 'false'))
            return
        snapshot = isinstance(value.kind, ListType) and _may_call_user_code(pattern, value.kind)
        wildcard_star = snapshot and any(isinstance(sub, ast.MatchStar) and sub.name is None
                                         for sub in pattern.patterns)
        test, item, rest = _items(emitter, pattern, value, checked_index=wildcard_star)
        if test != 'true':
            steps.append((False, test))
        children = []
        position = 0
        for sub in pattern.patterns:
            if isinstance(sub, ast.MatchStar):
                if sub.name is not None:
                    list_kind = emitter.kind(sub)
                    captured = Expression(rest(list_kind.element), list_kind)
                    if snapshot:
                        before, captured = emitter.capture(captured)
                        steps.append((True, before))
                    children.append((sub, captured, ''))
                continue
            if not (isinstance(sub, ast.MatchAs) and sub.name is None and sub.pattern is None):
                current = item(position)
                before = ''
                if snapshot:
                    before, current = emitter.capture(current)
                    if not wildcard_star:
                        steps.append((True, before))
                        before = ''
                children.append((sub, current, before))
            position += 1
        for sub, current, before in children:
            if before:
                steps.append((True, before))
            if isinstance(sub, ast.MatchStar):
                bind(sub, current)
            else:
                _match(emitter, sub, current, steps, bind)
        return
    if isinstance(pattern, (ast.MatchMapping, ast.MatchClass)):
        from .native_match_structural import emit
        for child, extracted in emit(emitter, pattern, value, steps):
            _match(emitter, child, extracted, steps, bind)
        return
    raise _unsupported(pattern, type(pattern).__name__)


def emit(emitter, node):
    from .native_classes import Expression
    from .native_unions import project, union_kind
    before, subject = emitter.capture(emitter.expression(node.subject))
    holder, matched = emitter.fresh(), emitter.fresh()
    code = before + 'let ' + holder + '=' + subject.code + ';let mut ' + matched + '=false;'
    if union_kind(subject.kind) and any(isinstance(case.pattern, ast.MatchSequence) for case in node.cases):
        # Each alternative runs the whole case chain against its own typed value.
        def chain(kind, text):
            return '{' + _chain(emitter, node, Expression('(' + text + ').clone()', kind), matched) + '}'
        return '{' + code + project(subject.kind, holder, chain) + ';}'
    return '{' + code + _chain(emitter, node, Expression(holder, subject.kind), matched) + '}'


def case_tests(emitter, case, value):
    steps, binds = [], []
    _match(emitter, case.pattern, value, steps,
           lambda target, captured: binds.append(emitter.assign_name(target, captured)))
    test, binds = _test(emitter, steps, binds)
    guard = 'true' if case.guard is None else emitter.condition(case.guard).code
    return test, binds, guard


def _chain(emitter, node, value, matched):
    code = ''
    for case in node.cases:
        test, binds, guard = case_tests(emitter, case, value)
        body = emitter.statements(case.body)
        code += ('if !' + matched + '{if ' + test + '{' + ''.join(binds) + 'if ' + guard + '{'
                 + matched + '=true;' + body + '}}}')
    return code
