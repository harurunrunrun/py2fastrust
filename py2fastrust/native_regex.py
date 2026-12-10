"""Lower literal CPython patterns to native predicates and greedy matchers."""
import ast
import re
import warnings
from dataclasses import dataclass
from re import _constants as regex, _parser as parser
from types import SimpleNamespace

from .call_semantics import CallBindingError, FunctionSignature


SIGNATURE = FunctionSignature.declaration(('pattern', 'string', 'flags'), default_names=('flags',))
FLAGS = re.ASCII | re.DOTALL | re.UNICODE
CATEGORIES = {
    regex.CATEGORY_DIGIT: ('isdecimal', "character.is_ascii_digit()"),
    regex.CATEGORY_SPACE: ('isspace', "matches!(character, '\\t'..='\\r' | ' ')"),
    regex.CATEGORY_WORD: ('isalnum', "character.is_ascii_alphanumeric()"),
}
NEGATED_CATEGORIES = {
    regex.CATEGORY_NOT_DIGIT: regex.CATEGORY_DIGIT,
    regex.CATEGORY_NOT_SPACE: regex.CATEGORY_SPACE,
    regex.CATEGORY_NOT_WORD: regex.CATEGORY_WORD,
}


@dataclass(frozen=True)
class Atom:
    predicate: str
    minimum: int = 1
    maximum: int | None = 1


@dataclass
class RegexCall:
    result: object
    binding: object = None
    atoms: tuple = ()
    error: str | None = None


class UnsupportedPattern(ValueError):
    pass


def _category(model, category, ascii_flag):
    positive = NEGATED_CATEGORIES.get(category, category)
    if positive not in CATEGORIES:
        raise UnsupportedPattern(f'character category {category} is unsupported')
    name, condition = CATEGORIES[positive]
    if not ascii_flag:
        model.__dict__.setdefault('framed_text_predicates', set()).add(('str', name, True))
        condition = f'native_str_{name}_code(character as u32)'
    if positive == regex.CATEGORY_WORD:
        condition = f"({condition} || character == '_')"
    return f'!({condition})' if positive != category else condition


def _predicate(model, operation, argument, flags):
    if operation in {regex.LITERAL, regex.NOT_LITERAL}:
        operator = '==' if operation == regex.LITERAL else '!='
        return f'(character as u32) {operator} {argument}'
    if operation == regex.ANY:
        return 'true' if flags & re.DOTALL else "character != '\\n'"
    if operation == regex.IN:
        negate = argument[0][0] == regex.NEGATE
        predicates = []
        for entry, value in argument[negate:]:
            if entry == regex.RANGE:
                lower, upper = value
                condition = f'({lower}..={upper}).contains(&(character as u32))'
            elif entry == regex.CATEGORY:
                condition = _category(model, value, flags & re.ASCII)
            elif entry == regex.LITERAL:
                condition = _predicate(model, entry, value, flags)
            else:
                raise UnsupportedPattern(f'character class operation {entry} is unsupported')
            predicates.append(condition)
        condition = ' || '.join(predicates)
        return f'!({condition})' if negate else condition
    raise UnsupportedPattern(f'regex operation {operation} is unsupported')


def _atoms(model, pattern, flags):
    if flags < 0 or flags & ~int(FLAGS):
        raise UnsupportedPattern('flags must be a combination of ASCII, DOTALL and UNICODE')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', FutureWarning)
            parsed = parser.parse(pattern, flags)
    except FutureWarning as error:
        raise UnsupportedPattern(f'pattern emits FutureWarning ({error})') from error
    except (re.error, OverflowError, RecursionError, ValueError) as error:
        raise UnsupportedPattern(f'invalid pattern ({error})') from error
    if parsed.state.groups != 1:
        raise UnsupportedPattern('capturing groups are unsupported')
    actual_flags = parsed.state.flags
    if actual_flags & ~int(FLAGS):
        raise UnsupportedPattern('inline flags must be a combination of ASCII, DOTALL and UNICODE')
    for operation, argument in parsed:
        if operation == regex.MAX_REPEAT:
            minimum, maximum, child = argument
            if len(child) != 1:
                raise UnsupportedPattern('greedy repetition requires one character predicate')
            predicate = _predicate(model, *child[0], actual_flags)
            if maximum:
                yield Atom(predicate, minimum, None if maximum == regex.MAXREPEAT else maximum)
        else:
            yield Atom(_predicate(model, operation, argument, actual_flags))


class RegexAdapter:
    NAMES = frozenset({'findall'})
    TYPES = frozenset()

    @staticmethod
    def member_type_name(name):
        return 'function'

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_aot_callables import binding_error
        from .native_classes import Cell, ClassUnsupported, shape

        try:
            binding = SIGNATURE.plan(metadata)
        except CallBindingError as error:
            target = SimpleNamespace(signature=SIGNATURE, qualified_name=identity.name, node=None)
            return RegexCall(factory('none'), error=binding_error(target, metadata, error))
        arguments = dict(zip(binding.argument_parameters, binding.arguments.evaluation_order))
        pattern = arguments['pattern'].expression
        flags = arguments['flags'].expression if 'flags' in arguments else None
        proof = 'literal str regex with native greedy character predicates'
        if not isinstance(pattern, ast.Constant) or type(pattern.value) is not str:
            raise ClassUnsupported(pattern, 're.findall() requires a literal str pattern; dynamic or bytes patterns are unsupported', proof=proof)
        if len(metadata.positional) > 2:
            raise ClassUnsupported(flags, 're.findall() requires flags as a keyword argument; positional flags are deprecated', proof=proof)
        if flags is not None and (not isinstance(flags, ast.Constant) or type(flags.value) not in {int, bool}):
            raise ClassUnsupported(flags, 're.findall() flags must be a literal integer keyword or inline regex flags', proof=proof)
        try:
            atoms = tuple(_atoms(model, pattern.value, 0 if flags is None else flags.value))
        except UnsupportedPattern as error:
            raise ClassUnsupported(pattern, f're.findall() {error}', proof=proof) from error
        values = iter(positional + [value for _, value in keywords])
        bound = binding.capture(lambda expression, parameter: next(values), defaults={'flags': None}).by_name
        text = shape(bound['string'])
        if text != 'str' and (model.final or text is not None):
            raise ClassUnsupported(arguments['string'].expression, 're.findall() requires a proved str search text', types=(('string', text),), proof=proof)
        return RegexCall(factory('list', (Cell('str'),)), binding, atoms)

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native import _string
        from .native_class_builtins import _error
        from .native_classes import Expression, shape

        wanted = shape(record.result)
        if record.error:
            return _error(emitter, node, wanted, _string(record.error) + '.to_owned()')
        values = iter(positional + [value for _, value in keywords])
        bound = record.binding.capture(lambda expression, parameter: next(values), defaults={'flags': None}).by_name
        atoms = record.atoms
        if not atoms:
            scan = (
                'let matches=input.char_indices().map(|_|NativeText::default())'
                '.chain(std::iter::once(NativeText::default())).collect();'
            )
        elif len(atoms) == 1:
            scan = _single_atom(atoms[0])
        else:
            scan = _sequence(atoms)
        result = 'matches' if emitter.rust_type(wanted) == 'Vec<NativeText>' else 'class_list(matches)'
        return Expression('{let input=(' + bound['string'].code + ').as_str();' + scan + result + '}', wanted)


def _single_atom(atom):
    bound = '' if atom.maximum is None else f' && count < {atom.maximum}'
    enough = 'true' if atom.minimum == 0 else f'count >= {atom.minimum}'
    count = atom.maximum is not None or atom.minimum != 0
    initialize = 'let mut count=0usize;' if count else ''
    advance = 'count+=1;' if count else ''
    return f'''
let mut matches=Vec::new();
let mut offset=0;
loop {{
    let mut end=offset;
    {initialize}
    while end<input.len(){bound} {{
        let character=input[end..].chars().next().unwrap();
        if !({atom.predicate}) {{break;}}
        end+=character.len_utf8();
        {advance}
    }}
    if {enough} {{matches.push(NativeText::from(&input[offset..end]));}}
    if end>offset {{offset=end;continue;}}
    if offset==input.len() {{break;}}
    offset+=input[offset..].chars().next().unwrap().len_utf8();
}}
'''


def _sequence(atoms):
    # A suffix slot is its successful match's end, or usize::MAX on failure.
    # Each repeated atom takes the furthest reachable start of a viable suffix.
    steps = []
    for atom in reversed(atoms):
        if atom.minimum == atom.maximum == 1:
            if atom.predicate == 'true':
                declaration = ''
                value = 'suffix[i+1]'
            else:
                declaration = 'let character=units[i].1;'
                value = f'if {atom.predicate} {{suffix[i+1]}} else {{usize::MAX}}'
            steps.append(f'''
scratch[units.len()]=usize::MAX;
for i in 0..units.len() {{
    {declaration}
    scratch[i]={value};
}}
''')
        else:
            if atom.predicate == 'true':
                declare_run = 'let run_end=units.len();'
                update_run = ''
            else:
                declare_run = 'let mut run_end=units.len();'
                update_run = f'''
    if i<units.len() {{
        let character=units[i].1;
        if !({atom.predicate}) {{run_end=i;}}
    }}
'''
            limit = 'run_end' if atom.maximum is None else f'run_end.min(i.saturating_add({atom.maximum}))'
            steps.append(f'''
let mut viable=usize::MAX;
for i in 0..=units.len() {{
    if suffix[i]!=usize::MAX {{viable=i;}}
    previous[i]=viable;
}}
{declare_run}
for i in (0..=units.len()).rev() {{
    {update_run}
    let start=previous[{limit}];
    scratch[i]=if start!=usize::MAX && start>=i.saturating_add({atom.minimum}) {{
        suffix[start]
    }} else {{usize::MAX}};
}}
''')
        steps.append('std::mem::swap(&mut suffix,&mut scratch);')
    previous = ('let mut previous=vec![usize::MAX;units.len()+1];'
                if any(atom.minimum != 1 or atom.maximum != 1 for atom in atoms) else '')
    return '''
let units:Vec<_>=input.char_indices().collect();
let mut suffix:Vec<_>=(0..=units.len()).collect();
let mut scratch=vec![usize::MAX;units.len()+1];
''' + previous + ''.join(steps) + '''
let byte_offset=|index:usize|units.get(index).map_or(input.len(),|unit|unit.0);
let mut matches=Vec::new();
let mut start=0;
while start<=units.len() {
    let end=suffix[start];
    if end==usize::MAX {start+=1;continue;}
    matches.push(NativeText::from(&input[byte_offset(start)..byte_offset(end)]));
    start=end.max(start+1);
}
'''
