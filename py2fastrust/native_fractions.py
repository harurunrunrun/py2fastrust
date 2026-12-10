"""Native exact rationals, independent of the selected ordinary integer width."""
import ast
from dataclasses import dataclass

from .native_types import EMPTY, EmptyType, alternatives


@dataclass(frozen=True)
class FractionKind:
    _native_fraction = True
    _native_reference_cloneable = True
    _native_stored_reference = True
    _native_kind_tag = 'fraction'
    _native_python_type_name = 'Fraction'


FRACTION = FractionKind()
INTEGERS = frozenset({'int', 'bool', 'int_bool'})
RATIONALS = INTEGERS | {FRACTION}
ARITHMETIC = {ast.Add: 'add', ast.Sub: 'subtract', ast.Mult: 'multiply', ast.Div: 'divide'}
FIELDS = frozenset({'numerator', 'denominator'})


def _bind(positional, keywords):
    if len(positional) > 2:
        return None, f'TypeError: Fraction.__new__() takes from 1 to 3 positional arguments but {len(positional) + 1} were given'
    values = dict(zip(('numerator', 'denominator'), positional))
    for key, value in keywords:
        if key not in FIELDS:
            return None, f'TypeError: Fraction.__new__() got an unexpected keyword argument {key!r}'
        if key in values:
            return None, f'TypeError: Fraction.__new__() got multiple values for argument {key!r}'
        values[key] = value
    return values, None


class FractionsAdapter:
    NAMES = TYPES = frozenset({'Fraction'})

    @staticmethod
    def match_type(emitter, node, value, name):
        from .native_unions import project

        return project(value.kind, value.code, lambda kind, code: str(kind == FRACTION).lower())

    @staticmethod
    def analyze(model, plan, node, identity, metadata, positional, keywords, environment, *, factory):
        from .native_classes import Cell, ClassUnsupported, InstanceType, shape
        from .native_linked_members import MemberCall

        values, error = _bind(positional, keywords)
        model.exceptions.require(node)
        if error:
            return MemberCall(factory(EMPTY), error)
        numerator = shape(values.get('numerator', Cell('int')))
        denominator = shape(values.get('denominator', Cell('none')))
        if numerator is None or denominator is None:
            if not model.final:
                return MemberCall(factory())
            raise ClassUnsupported(node, 'Fraction needs solved numerator and denominator representations',
                                   proof='typed Fraction constructor arguments')
        if any(isinstance(kind, InstanceType) or kind in {'wide', 'str'}
               for kind in (*alternatives(numerator), *alternatives(denominator))):
            raise ClassUnsupported(node, 'Fraction construction from text, a wide sentinel or source as_integer_ratio/Rational methods is not implemented; builtin integers, bool, float and other Fractions are supported',
                                   types=(('numerator', numerator), ('denominator', denominator)), proof='Fraction constructor conversion protocol')
        model.native_fractions_required = True
        return MemberCall(factory(FRACTION))

    @staticmethod
    def emit(emitter, node, identity, record, positional, keywords):
        from .native import _string
        from .native_class_builtins import _error
        from .native_classes import Expression, shape
        from .native_unions import project

        wanted = shape(record.result)
        if record.error:
            return _error(emitter, node, wanted, _string(record.error) + '.to_owned()')
        values, error = _bind(positional, keywords)
        assert error is None
        numerator = values.get('numerator', Expression(emitter.literal(0), 'int'))
        denominator = values.get('denominator', Expression('()', 'none'))

        def make(a, x, b, y):
            first = Expression(x, a)
            second = Expression(y, b)
            if b == 'none':
                if a == 'float':
                    native = emitter.at(f'NativeFraction::from_float({emitter.scalar(first).code})', node)
                elif a in RATIONALS:
                    native = _rational(emitter, first)
                else:
                    return _error(emitter, node, wanted, '"TypeError: argument should be a string or a Rational instance or have the as_integer_ratio() method".to_owned()').code
            elif a in RATIONALS and b in RATIONALS:
                native = emitter.at(f'NativeFraction::from_ratio({_borrow_rational(emitter, first)},{_borrow_rational(emitter, second)})', node)
            else:
                return _error(emitter, node, wanted, '"TypeError: both arguments should be Rational instances".to_owned()').code
            return 'Rc::new(' + native + ')'

        code = project(numerator.kind, numerator.code, lambda a, x:
                       project(denominator.kind, denominator.code, lambda b, y: make(a, x, b, y)))
        return Expression(code, wanted)


def _rational(emitter, value):
    if value.kind == FRACTION:
        return f'(*({value.code})).clone()'
    expression = emitter.number(value)
    integer = f'({expression}).clone()' if emitter.model.integer == 'bigint' else f'Int::exact_small(({expression}) as i128)'
    return f'NativeFraction::integer({integer})'


def _borrow_rational(emitter, value):
    if value.kind == FRACTION:
        return f'&({value.code})'
    return f'&({_rational(emitter, value)})'


def _fraction_pair(left, right):
    return FRACTION in alternatives(left) or FRACTION in alternatives(right)


def analyze_binary(model, plan, node, operator, left, right, identity):
    from .native_classes import ClassUnsupported, shape

    a, b = shape(left), shape(right)
    if not _fraction_pair(a, b):
        return None
    supported = RATIONALS | {'float'}
    if type(operator) not in ARITHMETIC or any(part not in supported for part in (*alternatives(a), *alternatives(b))):
        raise ClassUnsupported(node, 'Fraction arithmetic supports addition, subtraction, multiplication and true division with native real operands',
                               types=(('left', a), ('right', b)), proof='typed Fraction arithmetic protocol')
    result = model.cell(plan, node, identity=identity)
    for first in alternatives(a):
        for second in alternatives(b):
            kind = ('float' if 'float' in {first, second} or FRACTION not in {first, second} and isinstance(operator, ast.Div)
                    else FRACTION if FRACTION in {first, second} else 'int')
            model.contribute(result, model.cell_for_kind(kind), node)
    model.exceptions.require(node)
    return result


def _to_float(emitter, value, node):
    from .native_float_constructor import frame_value

    if value.kind == FRACTION:
        return emitter.at(f'({value.code}).to_float()', node)
    if value.kind == 'float':
        return emitter.scalar(value).code
    return frame_value(emitter, value, node)


def emit_binary(emitter, node, operator, left, right, wanted):
    from .native_classes import Expression
    from .native_float_identity import wrap
    from .native_unions import project

    if not _fraction_pair(left.kind, right.kind):
        return None

    def pair(a, x, b, y):
        if FRACTION not in {a, b}:
            first, second = Expression(f'({x}).clone()', a), Expression(f'({y}).clone()', b)
            return emitter.binary_builtin(operator, first, second, node, wanted).code
        first, second = Expression(x, a), Expression(y, b)
        name = ARITHMETIC[type(operator)]
        if 'float' in {a, b}:
            lhs, rhs = _to_float(emitter, first, node), _to_float(emitter, second, node)
            if isinstance(operator, ast.Div):
                code = emitter.at(f'native_float_div({lhs},{rhs})', node)
            else:
                sign = {'add': '+', 'subtract': '-', 'multiply': '*'}[name]
                code = f'({lhs}){sign}({rhs})'
            raw = Expression(wrap(emitter, code, node), 'float')
        else:
            code = f'NativeFraction::{name}({_borrow_rational(emitter, first)},{_borrow_rational(emitter, second)})'
            if isinstance(operator, ast.Div):
                code = emitter.at(code, node)
            raw = Expression('Rc::new(' + code + ')', FRACTION)
        return emitter.coerce(raw, wanted, node)

    code = project(left.kind, left.code, lambda a, x: project(right.kind, right.code, lambda b, y: pair(a, x, b, y)))
    return Expression(code, wanted)


def analyze_unary(model, plan, node, value):
    from .native_classes import ClassUnsupported, shape

    if shape(value) != FRACTION:
        return None
    if not isinstance(node.op, (ast.UAdd, ast.USub)):
        raise ClassUnsupported(node, 'Fraction unary arithmetic supports + and -', proof='typed Fraction unary arithmetic')
    return model.cell(plan, node, FRACTION)


def emit_unary(emitter, node, operator, value, wanted):
    from .native_classes import Expression

    if value.kind != FRACTION:
        return None
    code = f'({value.code}).negative()' if isinstance(operator, ast.USub) else f'(*({value.code})).clone()'
    return Expression(emitter.coerce(Expression('Rc::new(' + code + ')', FRACTION), wanted, node), wanted)


def comparison(emitter, node, operator, left, right):
    from .native_class_builtins import _type_name
    from .native_classes import Expression
    from .native_diagnostics import _OPERATORS
    from .native_unions import project

    rules = {ast.Eq: 'is_eq', ast.NotEq: 'is_eq', ast.Lt: 'is_lt', ast.LtE: 'is_le', ast.Gt: 'is_gt', ast.GtE: 'is_ge'}
    relation = rules.get(type(operator))
    if not _fraction_pair(left.kind, right.kind) or relation is None and not isinstance(operator, (ast.Is, ast.IsNot)):
        return None

    def pair(a, x, b, y):
        first, second = Expression(x, a), Expression(y, b)
        if FRACTION not in {a, b}:
            return emitter.comparison_builtin(operator, first, second, node)
        if isinstance(operator, (ast.Is, ast.IsNot)):
            equal = f'Rc::ptr_eq(&({x}),&({y}))' if a == b else 'false'
            return f'!({equal})' if isinstance(operator, ast.IsNot) else equal
        if a in RATIONALS and b in RATIONALS:
            order = f'Some(NativeFraction::compare({_borrow_rational(emitter, first)},{_borrow_rational(emitter, second)}))'
        elif a == 'float' or b == 'float':
            number, rational = (first, second) if a == 'float' else (second, first)
            order = f'({rational.code}).compare_float({emitter.scalar(number).code})'
            if a == 'float':
                order += '.map(std::cmp::Ordering::reverse)'
        elif isinstance(operator, (ast.Eq, ast.NotEq)):
            return str(isinstance(operator, ast.NotEq)).lower()
        else:
            text = (f'format!("TypeError: \'{_OPERATORS[type(operator)]}\' not supported between instances of \'{{}}\' and \'{{}}\'",'
                    f'{_type_name(emitter, first, node)},{_type_name(emitter, second, node)})')
            return emitter.at(f'Err::<bool,String>({text})', node)
        compare = f'({order}).is_some_and(std::cmp::Ordering::{relation})'
        return f'!({compare})' if isinstance(operator, ast.NotEq) else compare

    return project(left.kind, left.code, lambda a, x: project(right.kind, right.code, lambda b, y: pair(a, x, b, y)))


def analyze_attribute(model, plan, node, receiver):
    from .native_classes import shape

    if shape(receiver) == FRACTION and node.attr in FIELDS:
        return model.cell(plan, node, 'int')
    return None


def _ordinary_integer(emitter, value):
    if emitter.model.integer == 'bigint':
        return value
    return f'({value}).normalized().to_i128().expect("normalized fraction integer") as NativeInt'


def trunc(emitter, value):
    return _ordinary_integer(emitter, f'({value.code}).trunc()')


def emit_attribute(emitter, node, receiver):
    from .native_classes import Expression

    if receiver.kind == FRACTION and node.attr in FIELDS:
        return Expression(_ordinary_integer(emitter, f'({receiver.code}).{node.attr}.clone()'), 'int')
    return None


def show(emitter, value, node, representation):
    from .native_classes import ClassUnsupported
    from .native_integer_digit_limits import active

    if active(emitter.model):
        raise ClassUnsupported(node, 'displaying a Fraction with an explicitly configured integer digit limit needs checked formatting of both exact components',
                               proof='Fraction digit-limited formatting')
    method = 'representation' if representation else 'text'
    return f'({value.code}).{method}()'


def runtime(model):
    return RUNTIME if getattr(model, 'native_fractions_required', False) else ''


RUNTIME = r'''
#[derive(Clone)]
struct NativeFraction { numerator: Int, denominator: Int }

impl NativeFraction {
    fn integer(numerator: Int) -> Self {
        Self { numerator, denominator: Int::exact_small(1) }
    }

    fn gcd(left: &Int, right: &Int) -> Int {
        let mut a = if left.is_negative() { left.exact_neg() } else { left.clone() };
        let mut b = if right.is_negative() { right.exact_neg() } else { right.clone() };
        while !b.is_zero() {
            let remainder = a.exact_remainder(&b).expect("nonzero gcd divisor");
            a = b;
            b = remainder;
        }
        a
    }

    fn quotient(value: &Int, divisor: &Int) -> Int {
        if divisor == &Int::exact_small(1) { return value.clone(); }
        value.exact_divmod(divisor).expect("nonzero fraction divisor").0
    }

    fn reduced(numerator: Int, denominator: Int) -> Result<Self, String> {
        if denominator.is_zero() { return Err(format!("ZeroDivisionError: Fraction({}, 0)", numerator)); }
        if numerator.is_zero() { return Ok(Self::integer(numerator)); }
        let gcd = Self::gcd(&numerator, &denominator);
        let divisor = if denominator.is_negative() { gcd.exact_neg() } else { gcd };
        Ok(Self { numerator: Self::quotient(&numerator, &divisor), denominator: Self::quotient(&denominator, &divisor) })
    }

    fn from_ratio(a: &Self, b: &Self) -> Result<Self, String> {
        Self::reduced(a.numerator.exact_mul(&b.denominator), a.denominator.exact_mul(&b.numerator))
    }

    fn from_float(value: f64) -> Result<Self, String> {
        if value.is_nan() { return Err("ValueError: cannot convert NaN to integer ratio".to_owned()); }
        if value.is_infinite() { return Err("OverflowError: cannot convert Infinity to integer ratio".to_owned()); }
        if value == 0.0 { return Ok(Self::integer(Int::exact_small(0))); }
        let bits = value.to_bits();
        let exponent = ((bits >> 52) & 0x7ff) as i32;
        let mut significand = bits & ((1u64 << 52) - 1);
        let mut power = if exponent == 0 { -1074 } else { significand |= 1u64 << 52; exponent - 1075 };
        if power < 0 {
            let zeros = significand.trailing_zeros().min((-power) as u32);
            significand >>= zeros;
            power += zeros as i32;
        }
        let negative = value.is_sign_negative();
        if power >= 0 {
            let words = [significand as u32, (significand >> 32) as u32];
            let numerator = Int::exact_parts(negative, Int::nat_shl(&words, power as usize));
            Ok(Self::integer(numerator))
        } else {
            let numerator = Int::exact_small(if negative { -(significand as i128) } else { significand as i128 });
            let denominator = Int::exact_parts(false, Int::nat_shl(&[1], (-power) as usize));
            Ok(Self { numerator, denominator })
        }
    }

    fn combine(a: &Self, b: &Self, subtract: bool) -> Self {
        let common = Self::gcd(&a.denominator, &b.denominator);
        let left_factor = Self::quotient(&b.denominator, &common);
        let right_factor = Self::quotient(&a.denominator, &common);
        let left = a.numerator.exact_mul(&left_factor);
        let right = b.numerator.exact_mul(&right_factor);
        let numerator = if subtract { left.exact_add(&right.exact_neg()) } else { left.exact_add(&right) };
        if numerator.is_zero() { return Self::integer(numerator); }
        let reduction = Self::gcd(&numerator, &common);
        Self { numerator: Self::quotient(&numerator, &reduction),
               denominator: right_factor.exact_mul(&Self::quotient(&b.denominator, &reduction)) }
    }

    fn add(a: &Self, b: &Self) -> Self { Self::combine(a, b, false) }
    fn subtract(a: &Self, b: &Self) -> Self { Self::combine(a, b, true) }

    fn multiply(a: &Self, b: &Self) -> Self {
        if a.numerator.is_zero() || b.numerator.is_zero() { return Self::integer(Int::exact_small(0)); }
        let gcd_left = Self::gcd(&a.numerator, &b.denominator);
        let gcd_right = Self::gcd(&b.numerator, &a.denominator);
        Self { numerator: Self::quotient(&a.numerator, &gcd_left).exact_mul(&Self::quotient(&b.numerator, &gcd_right)),
               denominator: Self::quotient(&a.denominator, &gcd_right).exact_mul(&Self::quotient(&b.denominator, &gcd_left)) }
    }

    fn divide(a: &Self, b: &Self) -> Result<Self, String> {
        if b.numerator.is_zero() { return Err("ZeroDivisionError: Fraction(1, 0)".to_owned()); }
        let (numerator, denominator) = if b.numerator.is_negative() {
            (b.denominator.exact_neg(), b.numerator.exact_neg())
        } else { (b.denominator.clone(), b.numerator.clone()) };
        Ok(Self::multiply(a, &Self { numerator, denominator }))
    }

    fn negative(&self) -> Self {
        Self { numerator: self.numerator.exact_neg(), denominator: self.denominator.clone() }
    }

    fn absolute(&self) -> Self {
        if self.numerator.is_negative() { self.negative() } else { self.clone() }
    }

    fn trunc(&self) -> Int {
        let (quotient, remainder) = self.numerator.exact_divmod(&self.denominator).expect("nonzero fraction denominator");
        if self.numerator.is_negative() && !remainder.is_zero() {
            quotient.exact_add(&Int::exact_small(1))
        } else { quotient }
    }

    fn compare(a: &Self, b: &Self) -> std::cmp::Ordering {
        if a.denominator == b.denominator { return a.numerator.cmp(&b.numerator); }
        a.numerator.exact_mul(&b.denominator).cmp(&b.numerator.exact_mul(&a.denominator))
    }

    fn compare_float(&self, value: f64) -> Option<std::cmp::Ordering> {
        if value.is_nan() { return None; }
        if value == f64::INFINITY { return Some(std::cmp::Ordering::Less); }
        if value == f64::NEG_INFINITY { return Some(std::cmp::Ordering::Greater); }
        Some(Self::compare(self, &Self::from_float(value).expect("finite float")))
    }

    fn to_float(&self) -> Result<f64, String> { self.numerator.ratio(&self.denominator) }

    fn text(&self) -> String {
        if self.denominator == Int::exact_small(1) { return self.numerator.to_string(); }
        format!("{}/{}", self.numerator, self.denominator)
    }

    fn representation(&self) -> String { format!("Fraction({}, {})", self.numerator, self.denominator) }
}
'''
