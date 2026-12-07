"""sum() over int/bool/float items with CPython 3.14.4 builtin_sum_impl semantics.

The default start is int 0. Integer items accumulate as integers until the first
float, which is added with the ordinary int + float operation; from then on a
CompensatedSum (Neumaier) adds floats and integers converted with
PyLong_AsDouble rounding, and cs_to_double finishes the result.
"""
import ast

NUMBERS = frozenset({'int', 'bool', 'int_bool', 'float'})


def analyze(model, node, item_kinds, start, cell):
    from .native_classes import Cell, ClassUnsupported
    if 'float' not in item_kinds and start.root().tag != 'float':
        return None
    if not set(item_kinds) <= NUMBERS:
        raise ClassUnsupported(node, 'sum of floats mixed with non-numeric items needs the generic __add__ protocol; only builtin int, bool and float items are implemented',
                               proof='floating sum addition protocol')
    start_tag = start.root().tag
    if start_tag not in {None, 'int', 'bool', 'int_bool', 'float'}:
        raise ClassUnsupported(node, 'this sum start needs its numeric addition protocol; only builtin int, bool and float starts are implemented',
                               proof='sum start and addition result representation')
    result = cell()
    model.contribute(result, Cell('float'), node)
    if start_tag != 'float':
        model.contribute(result, start, node)
    return result


def emit(emitter, node, start, kind, wanted, member, accumulator, names=None):
    """Return (setup, action, finish) code around the item loop.

    builtin_sum_impl runs three phases: a C long accumulator for exact int and
    bool items, a Neumaier-compensated double accumulator once a float arrives
    (int items that fit a C long are converted), and plain object addition
    after an int overflows a C long or a float-phase int does not fit one; the
    float phase drops its compensation when it falls back. ``names`` fixes the
    state variables so separate calls share them.
    """
    from .native_classes import Expression
    from .native_unions import project, union_kind
    from .native_float_identity import wrap
    mode, small, hi, lo, gint, gfloat, gisfloat, scratch = names if names is not None else (emitter.fresh() for _ in range(8))
    bigint = emitter.model.integer == 'bigint'

    def to_double(code):
        if bigint:
            return emitter.at('(' + code + ').ratio(&Int::exact_small(1)).map_err(|_|"OverflowError: int too large to convert to float".to_owned())', node)
        return '((' + code + ') as f64)'

    def fits_long(code):
        if bigint:return '(' + code + ').to_i128().and_then(|value|i64::try_from(value).ok())'
        return 'i64::try_from((' + code + ') as i128).ok()'

    def from_long(code):
        return 'Int::from_i128((' + code + ') as i128)' if bigint else '((' + code + ') as NativeInt)'

    def cs_add(value):
        return ('{let x=' + value + ';let t=' + hi + '+x;if ' + hi + '.abs()>=x.abs(){' + lo + '+=(' + hi + '-t)+x;}else{'
                + lo + '+=(x-t)+' + hi + ';}' + hi + '=t;}')

    def int_add(left, right):
        return emitter.numeric.binary(ast.Add(), Expression(left, 'int'), Expression(right, 'int'), node).code

    setup = (f'let mut {mode}:u8;let mut {small}:i64=0;let mut {hi}:f64=0.0;let mut {lo}:f64=0.0;'
             f'let mut {gint}:NativeInt={emitter.literal(0)};let mut {gfloat}:f64=0.0;let mut {gisfloat}=false;')
    if start.kind == 'float':
        setup += f'{mode}=1;{hi}={emitter.scalar(start).code};'
    elif start.kind == 'bool':
        # PyLong_CheckExact(True) is false: a bool start takes the generic path.
        setup += f'{mode}=2;{gint}=({emitter.number(start)}).clone();'
    else:
        held = emitter.fresh()
        setup += (f'let {held}:NativeInt=({emitter.number(start)}).clone();match {fits_long(held + ".clone()")}{{Some({scratch})=>{{{mode}=0;{small}={scratch};}},'
                  f'None=>{{{mode}=2;{gint}={held};}}}}')

    def branch(item_kind, code):
        value = Expression('(' + code + ').clone()', item_kind)
        if item_kind == 'float':
            x = emitter.scalar(value).code
            return ('{let x:f64=' + x + ';match ' + mode + '{0=>{' + mode + '=1;' + hi + '=(' + small + ' as f64)+x;' + lo + '=0.0;}'
                    '1=>' + cs_add('x') + ','
                    '_=>{if ' + gisfloat + '{' + gfloat + '=' + gfloat + '+x;}else{' + gfloat + '=' + to_double(gint + '.clone()') + '+x;' + gisfloat + '=true;}}}}')
        number = emitter.number(value)
        item = emitter.fresh()
        generic = ('if ' + gisfloat + '{' + gfloat + '=' + gfloat + '+' + to_double(item + '.clone()') + ';}else{' + gint + '='
                   + int_add(gint + '.clone()', item + '.clone()') + ';}')
        return ('{let ' + item + ':NativeInt=' + number + ';match ' + mode + '{'
                '0=>match ' + fits_long(item + '.clone()') + '.and_then(|value|' + small + '.checked_add(value)){Some(total)=>{' + small + '=total;}'
                'None=>{' + gint + '=' + int_add(from_long(small), item + '.clone()') + ';' + gisfloat + '=false;' + mode + '=2;}},'
                '1=>match ' + fits_long(item + '.clone()') + '{Some(value)=>' + cs_add('value as f64') + ','
                'None=>{' + gfloat + '=' + hi + '+' + to_double(item + '.clone()') + ';' + gisfloat + '=true;' + mode + '=2;}},'
                '_=>{' + generic + '}}}')

    action = (project(kind, member, branch) if union_kind(kind) else branch(kind, member)) + ';'
    total = wrap(emitter, '(if ' + lo + '!=0.0&&' + lo + '.is_finite(){' + hi + '+' + lo + '}else{' + hi + '})', node)
    generic_float = wrap(emitter, gfloat, node)
    if start.kind == 'float':
        finish = (accumulator + '=if ' + mode + '==1{' + emitter.coerce(Expression(total, 'float'), wanted, node) + '}else{'
                  + emitter.coerce(Expression(generic_float, 'float'), wanted, node) + '};')
    else:
        finish = (accumulator + '=match ' + mode + '{0=>' + emitter.coerce(Expression(from_long(small), 'int'), wanted, node) + ','
                  '1=>' + emitter.coerce(Expression(total, 'float'), wanted, node) + ','
                  '_=>if ' + gisfloat + '{' + emitter.coerce(Expression(generic_float, 'float'), wanted, node) + '}else{'
                  + emitter.coerce(Expression(gint + '.clone()', 'int'), wanted, node) + '}};')
    return setup, action, finish


def requires_frames(unit, analysis):
    """Route sum() calls whose items may be floats to the framed reducer."""
    from .native_types import ListType, TupleType, TupleSequenceType, alternatives
    def floating(kind):
        for choice in alternatives(kind):
            if choice == 'float':
                return True
            if isinstance(choice, (ListType, TupleSequenceType)) and floating(choice.element):
                return True
            if isinstance(choice, TupleType) and any(floating(field) for field in choice.fields):
                return True
        return False
    for node in ast.walk(unit.tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'sum' and node.args):
            continue
        source = node.args[0]
        probes = [source.elt] if isinstance(source, (ast.GeneratorExp, ast.ListComp, ast.SetComp)) else [source]
        if len(node.args) > 1:
            probes.append(node.args[1])
        for probe in probes:
            try:
                ordinal = unit.ordinal(probe)
            except KeyError:
                continue
            if any(floating(facts.expressions.get(ordinal)) for facts in analysis.scopes.values()):
                return True
    return False
