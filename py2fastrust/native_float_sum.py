"""sum() over int/bool/float items with CPython 3.14.4 builtin_sum_impl semantics.

The default start is int 0. Integer items accumulate as integers until the first
float, which is added with the ordinary int + float operation; from then on a
CompensatedSum (Neumaier) adds floats and integers converted with
PyLong_AsDouble rounding, and cs_to_double finishes the result.

A complex result (a complex start, or an int/float result plus a complex item)
enters the complex phase: one CompensatedSum per component; int items that fit
a C long and floats add to the real sum only; any other item falls back to
plain complex addition (3.14 mixed-mode rules keep the imaginary part).
"""
import ast

NUMBERS = frozenset({'int', 'bool', 'int_bool', 'float', 'complex'})


def analyze(model, node, item_kinds, start, cell):
    from .native_classes import Cell, ClassUnsupported
    if not {'float', 'complex'} & set(item_kinds) and start.root().tag not in {'float', 'complex'}:
        return None
    if not set(item_kinds) <= NUMBERS:
        raise ClassUnsupported(node, 'sum of floats mixed with non-numeric items needs the generic __add__ protocol; only builtin int, bool, float and complex items are implemented',
                               proof='floating sum addition protocol')
    start_tag = start.root().tag
    if start_tag not in {None, 'int', 'bool', 'int_bool', 'float', 'complex'}:
        raise ClassUnsupported(node, 'this sum start needs its numeric addition protocol; only builtin int, bool, float and complex starts are implemented',
                               proof='sum start and addition result representation')
    result = cell()
    complex_items = 'complex' in item_kinds
    if start_tag == 'complex':
        model.contribute(result, Cell('complex'), node)
        return result
    if 'float' in item_kinds or start_tag == 'float':
        model.contribute(result, Cell('float'), node)
    if complex_items:
        model.contribute(result, Cell('complex'), node)
    if start_tag != 'float':
        model.contribute(result, start, node)
    if start_tag in {'bool', 'int_bool'}:
        # True + 2 is the int 3; an empty iterable returns the bool start itself.
        model.contribute(result, Cell('int'), node)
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
    # Complex phase state: compensated real/imaginary sums (mode 3) and the plain complex fallback (mode 4).
    rhi, rlo, ihi, ilo, gre, gim = (mode + suffix for suffix in ('_rhi', '_rlo', '_ihi', '_ilo', '_gre', '_gim'))
    bigint = emitter.model.integer == 'bigint'
    from .native_types import alternatives
    # The immediate-generator caller passes the item kind only to the step; the result kind tells every phase.
    complex_used = 'complex' in (alternatives(kind) or (kind,)) or start.kind == 'complex' or 'complex' in (alternatives(wanted) or (wanted,))

    def to_double(code):
        if bigint:
            return emitter.at('(' + code + ').ratio(&Int::exact_small(1)).map_err(|_|"OverflowError: int too large to convert to float".to_owned())', node)
        return '((' + code + ') as f64)'

    def fits_long(code):
        if bigint:return '(' + code + ').to_i128().and_then(|value|i64::try_from(value).ok())'
        return 'i64::try_from((' + code + ') as i128).ok()'

    def from_long(code):
        return 'Int::from_i128((' + code + ') as i128)' if bigint else '((' + code + ') as NativeInt)'

    def cs_add(value, hi=hi, lo=lo):
        return ('{let x=' + value + ';let t=' + hi + '+x;if ' + hi + '.abs()>=x.abs(){' + lo + '+=(' + hi + '-t)+x;}else{'
                + lo + '+=(x-t)+' + hi + ';}' + hi + '=t;}')

    def cs_total(hi, lo):
        return '(if ' + lo + '!=0.0&&' + lo + '.is_finite(){' + hi + '+' + lo + '}else{' + hi + '})'

    def enter_complex(real, imag):
        # 3.14 mixed-mode addition (C99 Annex G): real + z is complex(real + z.real, z.imag).
        return mode + '=3;' + rhi + '=' + real + ';' + rlo + '=0.0;' + ihi + '=' + imag + ';' + ilo + '=0.0;'

    def int_add(left, right):
        return emitter.numeric.binary(ast.Add(), Expression(left, 'int'), Expression(right, 'int'), node).code

    setup = (f'let mut {mode}:u8;let mut {small}:i64=0;let mut {hi}:f64=0.0;let mut {lo}:f64=0.0;'
             f'let mut {gint}:NativeInt={emitter.literal(0)};let mut {gfloat}:f64=0.0;let mut {gisfloat}=false;')
    if complex_used:
        setup += ''.join('let mut ' + name + ':f64=0.0;' for name in (rhi, rlo, ihi, ilo, gre, gim))
    if start.kind == 'complex':
        held = emitter.fresh()
        setup += f'let {held}=({start.code}).clone();' + enter_complex(held + '.real', held + '.imag')
    elif start.kind == 'float':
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
        if item_kind == 'complex':
            z = emitter.fresh()
            generic = (mode + '=4;if ' + gisfloat + '{' + gre + '=' + gfloat + '+' + z + '.real;}else{' + gre + '=' + to_double(gint + '.clone()') + '+' + z + '.real;}'
                       + gim + '=' + z + '.imag;')
            return ('{let ' + z + '=' + value.code + ';match ' + mode + '{0=>{' + enter_complex('(' + small + ' as f64)+' + z + '.real', z + '.imag') + '}'
                    '1=>{let total=' + cs_total(hi, lo) + ';' + enter_complex('total+' + z + '.real', z + '.imag') + '}'
                    '3=>{' + cs_add(z + '.real', rhi, rlo) + cs_add(z + '.imag', ihi, ilo) + '}'
                    '4=>{' + gre + '+=' + z + '.real;' + gim + '+=' + z + '.imag;}'
                    '_=>{' + generic + '}}}')
        if item_kind == 'float':
            x = emitter.scalar(value).code
            complex_arms = ('3=>{' + cs_add('x', rhi, rlo) + '}4=>{' + gre + '+=x;}') if complex_used else ''
            return ('{let x:f64=' + x + ';match ' + mode + '{0=>{' + mode + '=1;' + hi + '=(' + small + ' as f64)+x;' + lo + '=0.0;}'
                    '1=>' + cs_add('x') + ',' + complex_arms +
                    '_=>{if ' + gisfloat + '{' + gfloat + '=' + gfloat + '+x;}else{' + gfloat + '=' + to_double(gint + '.clone()') + '+x;' + gisfloat + '=true;}}}}')
        number = emitter.number(value)
        item = emitter.fresh()
        generic = ('if ' + gisfloat + '{' + gfloat + '=' + gfloat + '+' + to_double(item + '.clone()') + ';}else{' + gint + '='
                   + int_add(gint + '.clone()', item + '.clone()') + ';}')
        complex_arms = ''
        if complex_used:
            # An int that does not fit a C long leaves the compensated complex phase for plain complex addition.
            complex_arms = ('3=>match ' + fits_long(item + '.clone()') + '{Some(value)=>{' + cs_add('value as f64', rhi, rlo) + '}'
                            'None=>{' + gre + '=' + cs_total(rhi, rlo) + '+' + to_double(item + '.clone()') + ';' + gim + '=' + cs_total(ihi, ilo) + ';' + mode + '=4;}},'
                            '4=>{' + gre + '+=' + to_double(item + '.clone()') + ';}')
        return ('{let ' + item + ':NativeInt=' + number + ';match ' + mode + '{'
                '0=>match ' + fits_long(item + '.clone()') + '.and_then(|value|' + small + '.checked_add(value)){Some(total)=>{' + small + '=total;}'
                'None=>{' + gint + '=' + int_add(from_long(small), item + '.clone()') + ';' + gisfloat + '=false;' + mode + '=2;}},'
                '1=>match ' + fits_long(item + '.clone()') + '{Some(value)=>' + cs_add('value as f64') + ','
                'None=>{' + gfloat + '=' + hi + '+' + to_double(item + '.clone()') + ';' + gisfloat + '=true;' + mode + '=2;}},'
                + complex_arms + '_=>{' + generic + '}}}')

    action = (project(kind, member, branch) if union_kind(kind) else branch(kind, member)) + ';'
    touched = None
    if start.kind == 'bool':
        touched, original = mode + '_touched', mode + '_start'
        setup = 'let mut ' + touched + '=false;let ' + original + '=(' + start.code + ').clone();' + setup
        action = touched + '=true;' + action
    total = wrap(emitter, '(if ' + lo + '!=0.0&&' + lo + '.is_finite(){' + hi + '+' + lo + '}else{' + hi + '})', node)
    generic_float = wrap(emitter, gfloat, node)
    # Float results are reachable exactly when the analyzed result kind includes float.
    floating = 'float' in (alternatives(wanted) or (wanted,))
    unreachable = 'unreachable!()'
    float_total = emitter.coerce(Expression(total, 'float'), wanted, node) if floating else unreachable
    float_generic = emitter.coerce(Expression(generic_float, 'float'), wanted, node) if floating else unreachable
    complex_arms = ''
    if complex_used:
        complex_total = emitter.coerce(Expression('NativeComplex{real:' + cs_total(rhi, rlo) + ',imag:' + cs_total(ihi, ilo) + '}', 'complex'), wanted, node)
        generic_complex = emitter.coerce(Expression('NativeComplex{real:' + gre + ',imag:' + gim + '}', 'complex'), wanted, node)
        complex_arms = '3=>' + complex_total + ',4=>' + generic_complex + ','
    if start.kind == 'complex':
        finish = accumulator + '=if ' + mode + '==3{' + complex_total + '}else{' + generic_complex + '};'
    elif start.kind == 'float':
        finish = accumulator + '=match ' + mode + '{1=>' + float_total + ',' + complex_arms + '_=>' + float_generic + '};'
    elif touched is not None:
        # A bool start takes the generic path; untouched, the start object itself is the result.
        finish = (accumulator + '=if !' + touched + '{' + emitter.coerce(Expression(original, 'bool'), wanted, node) + '}else{match ' + mode + '{'
                  + complex_arms + '_=>if ' + gisfloat + '{' + float_generic + '}else{'
                  + emitter.coerce(Expression(gint + '.clone()', 'int'), wanted, node) + '}}};')
    else:
        finish = (accumulator + '=match ' + mode + '{0=>' + emitter.coerce(Expression(from_long(small), 'int'), wanted, node) + ','
                  '1=>' + float_total + ',' + complex_arms +
                  '_=>if ' + gisfloat + '{' + float_generic + '}else{'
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
