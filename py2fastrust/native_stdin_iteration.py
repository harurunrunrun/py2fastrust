"""Iteration over sys.stdin and sys.stdin.buffer as successive readline results.

TextIOWrapper/BufferedReader iteration returns readline() until it yields an
empty string or bytes at end of file. The cursor reads through the same native
input buffer as input() and readline(), so interleaved reads keep their order.
"""

TAGS = {'stdin': 'str', 'stdin_buffer': 'bytes', 'stdin_file': 'str'}


def source_cursor(registry, plan, node, value, identity, operation):
    from .native_classes import shape, domain
    kind = shape(value)
    if domain(kind) not in TAGS or operation != 'source':
        return None
    if domain(kind) in {'stdin', 'stdin_buffer'}:
        from .native_open_stdin import competing_reader
        competing_reader(registry.model)
    record = registry._record(plan, node, 'stdin_lines', identity)
    from .native_iterator_hints import ABSENT
    record.hint_protocol = ABSENT
    record.adapter = StdinCursor
    registry._contribute(record.source, value, node)
    registry._contribute(record.element, registry.model.cell_for_kind(TAGS[domain(kind)]), node)
    return record.kind


def analyze_next(model, plan, node, value):
    """next(sys.stdin) / next(sys.stdin.buffer): the stream is its own iterator (readline, StopIteration at EOF)."""
    from .native_classes import shape, domain
    from .native_types import alternatives
    kinds = alternatives(shape(value))
    if not kinds or not all(domain(kind) in TAGS for kind in kinds) or len({domain(kind) for kind in kinds}) != 1:
        return None
    if domain(kinds[0]) in {'stdin', 'stdin_buffer'}:
        from .native_open_stdin import competing_reader
        competing_reader(model)
    model.__dict__.setdefault('stdin_next_sites', set()).add((plan.index, id(node)))
    return model.cell_for_kind(TAGS[domain(kinds[0])])


def emit_next(emitter, node, arguments, wanted):
    from .native_classes import Expression, domain
    from .native_types import alternatives
    if (emitter.plan.index, id(node)) not in getattr(emitter.model, 'stdin_next_sites', ()):
        return None
    tag = domain(alternatives(arguments[0].kind)[0])
    binary = tag == 'stdin_buffer'
    read = emitter.at('class_read_bytes(&class_scope,true)' if binary else 'class_file0_readline(&class_scope)' if tag == 'stdin_file'
                      else 'class_read_text(&class_scope,true,false)', node)
    line = emitter.fresh()
    item = Expression(line if binary else 'NativeText::from(' + line + ')', 'bytes' if binary else 'str')
    if len(arguments) == 2:
        absent = emitter.coerce(arguments[1], wanted, node)
    else:
        from .native_exception_values import stop_iteration
        absent = stop_iteration(emitter, node, wanted)
    return Expression('{let _=&(' + arguments[0].code + ');let ' + line + '=' + read + ';if ' + line + '.is_empty(){' + absent + '}else{'
                      + emitter.coerce(item, wanted, node) + '}}', wanted)


def construct_cursor(registry, emitter, node, value, kind):
    from .native_classes import Expression, domain
    if domain(value.kind) not in TAGS:
        return None
    if kind is None:
        kind = registry.sites[emitter.plan.index, id(node), 'stdin_lines', None].kind
    if getattr(kind.record, 'adapter', None) is not StdinCursor:
        return None
    kind.record.emitted = True
    return Expression('Rc::new(RefCell::new(ClassIteratorState_' + str(kind.index) + '{done:false}))', kind)


class StdinCursor:
    @staticmethod
    def owned(record):
        return ()

    @staticmethod
    def demand(registry, plan, node, record, environment, active):
        return record.element

    @staticmethod
    def may_call(registry, record, seen):
        return False

    @staticmethod
    def fields(emitter, record):
        return 'done:bool'

    @staticmethod
    def pull(registry, emitter, node, value, active):
        from .native_classes import Expression, shape, domain
        record = value.kind.record
        wanted = shape(record.element)
        binary = domain(shape(record.source)) == 'stdin_buffer'
        source_tag = domain(shape(record.source))
        read = emitter.at('class_read_bytes(&class_scope,true)' if binary else 'class_file0_readline(&class_scope)' if source_tag == 'stdin_file'
                          else 'class_read_text(&class_scope,true,false)', node)
        line = emitter.fresh()
        item = Expression(line if binary else 'NativeText::from(' + line + ')', 'bytes' if binary else 'str')
        converted = emitter.coerce(item, wanted, node)
        code = ('if ' + value.code + '.borrow().done{None}else{let ' + line + '=' + read + ';if ' + line
                + '.is_empty(){' + value.code + '.borrow_mut().done=true;None}else{Some(' + converted + ')}}')
        return Expression(code, wanted)


def requires_frames(unit):
    """Route loops over, and readlines() calls on, a stdin stream attribute."""
    import ast
    stream = lambda value: isinstance(value, ast.Attribute) and value.attr in {'stdin', 'buffer'}
    # Names bound to a stream attribute (stream = sys.stdin) take the same route;
    # the class backend proves the bound value before using it.
    aliases = {target.id for node in ast.walk(unit.tree) if isinstance(node, ast.Assign) and stream(node.value)
               for target in node.targets if isinstance(target, ast.Name)}
    for node in ast.walk(unit.tree):
        source = node.iter if isinstance(node, (ast.For, ast.comprehension)) else None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'readlines':
            source = node.func.value
        if stream(source) or isinstance(source, ast.Name) and source.id in aliases:
            return True
    return False
