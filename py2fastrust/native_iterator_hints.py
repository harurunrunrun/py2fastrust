"""Provider-owned length-hint certificates for actual typed iterator values.

An unregistered capability is unknown, never an assertion that a Python slot
is absent. Canonical constructors publish these proofs with their own layout.
"""
import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class AbsentHint:
    def dictionary_sources(self, record):
        return ()

    def emit(self, emitter, node, value):
        return '8_usize'


ABSENT = AbsentHint()


@dataclass(frozen=True)
class RepeatHint:
    def dictionary_sources(self, record):
        return ()

    def emit(self, emitter, node, value):
        # Infinite repeat's __length_hint__ raises TypeError; LengthHint
        # suppresses that exception and uses the consumer's default.
        return '(' + value.code + ').borrow().remaining.unwrap_or(8_usize)'


REPEAT = RepeatHint()


def analyze_repeat_method(model, plan, node, environment):
    from .native_class_iterators import iterator_kind
    from .native_classes import shape
    from .native_types import alternatives

    method = node.func
    if not isinstance(method, ast.Attribute) or method.attr != '__length_hint__':
        return None
    site = (plan.index, id(node))
    model.iterators.repeat_hint_calls.discard(site)
    if any(isinstance(arg, ast.Starred) for arg in node.args) or any(kw.arg is None for kw in node.keywords):
        return None
    receiver = shape(model.expression(plan, method.value, environment))
    if receiver is None and not model.final:
        return model.cell(plan, node)
    kinds = alternatives(receiver)
    if not kinds or not all(iterator_kind(kind) and kind.record.hint_protocol is REPEAT for kind in kinds):
        return None
    for argument in node.args:
        model.expression(plan, argument, environment)
    for keyword in node.keywords:
        model.expression(plan, keyword.value, environment)
    model.iterators.repeat_hint_calls.add(site)
    return model.cell(plan, node, 'int')


def emit_repeat_method(emitter, node):
    from .native_classes import Expression
    from .native_unions import project, union_kind

    if (emitter.plan.index, id(node)) not in emitter.model.iterators.repeat_hint_calls:
        return None
    setup, owner = emitter.capture(emitter.expression(node.func.value))
    if node.args or node.keywords:
        for argument in [*node.args, *(kw.value for kw in node.keywords)]:
            setup += 'let _=' + emitter.expression(argument).code + ';'
        if node.keywords:
            message = 'TypeError: repeat.__length_hint__() takes no keyword arguments'
        else:
            message = f'TypeError: repeat.__length_hint__() takes no arguments ({len(node.args)} given)'
        result = emitter.at(f'Err::<NativeInt,String>("{message}".to_owned())', node)
    else:
        def remaining(_kind, value):
            count = emitter.fresh()
            return '{let ' + count + '=(' + value + ').borrow().remaining;' + count + '}'

        count = project(owner.kind, owner.code, remaining) if union_kind(owner.kind) else remaining(owner.kind, owner.code)
        result = emitter.at(count + '.map(class_from_usize).ok_or_else(||"TypeError: len() of unsized object".to_owned())', node)
    return Expression('{' + setup + result + '}', 'int')


@dataclass(frozen=True)
class SourceHint:
    reverse: bool = False

    def dictionary_sources(self, record):
        return (record.source,)

    def emit(self, emitter, node, value):
        from .native_classes import shape
        from .native_types import alternatives
        from .native_unions import union_kind
        record = value.kind.record
        kind = shape(record.source)
        owner, state = emitter.fresh(), emitter.fresh()
        # A projected union arm can supply a temporary Rc expression. Extend
        # its lifetime for this hint without cloning or moving the owner.
        prefix = '{let ' + owner + '=&(' + value.code + ');let ' + state + '=' + owner + '.borrow();'
        if union_kind(kind):
            arms = []
            for index, choice in enumerate(alternatives(kind)):
                source = emitter.fresh()
                body = self.source(emitter, node, choice, source, state + '.index')
                arms.append('ClassIteratorSource_' + str(record.index) + '::V' + str(index)
                            + '(' + source + ')=>' + body)
            return prefix + 'match &' + state + '.source{' + ','.join(arms) + '}}'
        return prefix + self.source(emitter, node, kind, state + '.source', state + '.index') + '}'

    def source(self, emitter, node, kind, source, index):
        from .native_class_iterators import default_noniterable
        from .native_classes import domain, ClassUnsupported
        from .native_set_cursors import accepts, hint
        if accepts(emitter.model, kind):
            return hint(emitter, node, kind, source)
        if not self.reverse and default_noniterable(emitter.model, kind):
            # Forward cursor construction raises before storing this variant.
            return 'unreachable!("noniterable source cannot own a cursor")'
        tag = domain(kind)
        if getattr(kind, '_native_class_deque', False):
            return '(' + source + ').remaining'
        if tag == 'range':
            if self.reverse:
                emitter.model.iterator_hint_reverse_range = True
                return emitter.at('class_iterator_reverse_range_length(&(' + source
                    + ').first,&(' + source + ').cursor,&(' + source + ').step,('
                    + source + ').active)', node)
            emitter.model.list_extend_range = True
            active = '(' + source + ').active' if emitter.model.integer != 'bigint' else 'true'
            length = emitter.at('class_list_extend_range_length(&(' + source + ').cursor,&('
                                + source + ').stop,&(' + source + ').step)', node)
            return 'if ' + active + '{' + length + '}else{0_usize}'
        if tag in {'list', 'tuple_sequence', 'tuple', 'bytes', 'str'}:
            owner = emitter.fresh()
            current = '(' + source + ').source' if self.reverse else '(' + source + ')'
            end = '(' + source + ').end' if self.reverse else index
            if tag == 'list':
                length = owner + '.borrow().len()'
            elif tag == 'tuple_sequence':
                length = owner + '.as_slice().len()'
            elif tag == 'tuple':
                length = str(len(kind.fields)) + '_usize'
            elif tag == 'str' and emitter.model.string_mode != 'ascii':
                retained = '..' + end if self.reverse else end + '..'
                return (current + '.as_ref().map_or(0,|' + owner + '|' + owner + '.get('
                        + retained + ').map_or(0,|text|text.chars().count()))')
            else:
                length = owner + '.len()'
            remaining = ('if ' + end + '<=(' + length + '){' + end + '}else{0_usize}'
                         if self.reverse else '(' + length + ').saturating_sub(' + end + ')')
            return current + '.as_ref().map_or(0,|' + owner + '|' + remaining + ')'
        from .native_dictionary_positions import dictionary_kind
        # dictreviter's __length_hint__ is the same checked remaining count.
        if dictionary_kind(kind):
            return emitter.model.mappings.views.hint_cursor(emitter,node,kind,source)
        raise ClassUnsupported(node, "this iterable consumer needs its source cursor's checked remaining-position length hint; that provider capability is not implemented",
                               types=(('iterator source', kind),), proof='registered source cursor remaining-length hint')


@dataclass(frozen=True)
class IndexedOwnerHint:
    reverse: bool = False

    def dictionary_sources(self, record):
        return ()

    def emit(self, emitter, node, value):
        retained, state, owner = emitter.fresh(), emitter.fresh(), emitter.fresh()
        length = owner + '.0.borrow().len()'
        from .native_classes import shape
        from .native_unions import union_kind, project
        record = getattr(value.kind, 'record', None)
        source_kind = shape(record.source) if record is not None and getattr(record, 'source', None) is not None else None
        if union_kind(source_kind):
            # Alternative indexed owners (for example arrays of different
            # typecodes) share the layout but not the Rust type.
            length = project(source_kind, owner, lambda kind, code: '{let len=(' + code + ').0.borrow().len();len}')
        count = state + '.index'
        remaining = ('if ' + count + '<=(' + length + '){' + count + '}else{0_usize}'
                     if self.reverse else '(' + length + ').saturating_sub(' + count + ')')
        return '{let ' + retained + '=&(' + value.code + ');let ' + state + '=' + retained + '.borrow();' + state + '.source.as_ref().map_or(0,|' + owner + '|' + remaining + ')}'


def analyze_source_hint(model, plan, node, value, environment, consumer):
    """Bind a cursor provider's source callbacks only at a reached LengthHint."""
    from .native_classes import Environment, shape
    from .native_types import alternatives

    kinds = alternatives(shape(value))
    providers = [
        getattr(getattr(getattr(kind, 'record', None), 'hint_protocol', None), 'analyze_hint', None)
        for kind in kinds
    ]
    if not any(providers):
        return False
    continuation = None
    for kind, provider in zip(kinds, providers):
        branch = Environment(environment)
        if provider is not None:
            provider(model, plan, node, kind.record, branch)
        else:
            from .native_source_lengths import analyze_length
            analyze_length(model, plan, node, model.cell_for_kind(kind), branch,
                           identity=('length_hint', consumer))
        continuation = model.join(continuation, branch, node, 'cursor_length_hint')
    model.replace_environment(environment, continuation)
    return True


def emit(emitter, node, value):
    from .native_classes import ClassUnsupported
    from .native_finite_cursors import members
    from .native_unions import union_kind
    if union_kind(value.kind)and members(emitter.model.iterators,value.kind):
        from .native_classes import Expression
        from .native_unions import project
        return project(value.kind,value.code,lambda kind,code:emit(emitter,node,Expression(code,kind)))
    capability = value.kind.record.hint_protocol
    if capability is None:
        raise ClassUnsupported(node, "this iterable consumer needs its iterator provider's remaining-length hint protocol; the provider has not published an absent-slot or implemented-state certificate",
                               types=(('iterable', value.kind),), proof='provider-owned iterator length hint')
    return capability.emit(emitter, node, value)


def runtime(model):
    if not getattr(model, 'iterator_hint_reverse_range', False):
        return ''
    if model.integer == 'bigint':
        count = '''let distance=if step.is_negative(){first.sub(cursor)}else{cursor.sub(first)};
        let length=distance.divmod(&step.abs()).unwrap().0.add(&Int::from_i128(1));
        length.to_i128().and_then(|value|isize::try_from(value).ok()).map(|value|value as usize)'''
    else:
        count = '''let distance=if *step>0{(*cursor as u128).wrapping_sub(*first as u128)}else{(*first as u128).wrapping_sub(*cursor as u128)};
        let length=(distance/(step.unsigned_abs()as u128)).checked_add(1);
        length.and_then(|value|isize::try_from(value).ok()).map(|value|value as usize)'''
    return 'fn class_iterator_reverse_range_length(first:&NativeInt,cursor:&NativeInt,step:&NativeInt,active:bool)->Result<usize,String>{if !active{return Ok(0);}({' + count + '}).ok_or_else(||"OverflowError: Python int too large to convert to C ssize_t".to_owned())}'
