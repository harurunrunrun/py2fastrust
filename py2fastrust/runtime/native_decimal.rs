#[derive(Clone)]
enum DecimalCoefficient {
    Finite(Int),
    Infinity,
    Nan(bool, String),
}

#[derive(Clone)]
struct NativeDecimal {
    negative: bool,
    coefficient: DecimalCoefficient,
    exponent: i128,
}

impl NativeDecimal {
    const PRECISION: usize = 28;
    const MAX_ADJUSTED: i128 = 999999;
    const TINY: i128 = -1000026;

    fn finite(negative: bool, coefficient: Int, exponent: i128) -> Self {
        Self { negative, coefficient: DecimalCoefficient::Finite(coefficient), exponent }
    }

    fn from_int(value: Int) -> Self {
        let negative = value.is_negative();
        Self::finite(negative, if negative { value.exact_neg() } else { value }, 0)
    }

    fn coefficient(digits: &str) -> Int {
        digits.as_bytes().chunks(18).fold(Int::exact_small(0), |value, chunk| {
            let mut scale = 1_i128;
            let mut word = 0_i128;
            for byte in chunk {
                scale *= 10;
                word = word * 10 + (byte - b'0') as i128;
            }
            value.exact_mul(&Int::exact_small(scale)).exact_add(&Int::exact_small(word))
        })
    }

    fn invalid(signal: &str) -> String {
        format!("decimal.InvalidOperation: [<class 'decimal.{signal}'>]")
    }

    fn parse(source: &str) -> Result<Self, String> {
        let text: String = source.trim().chars().filter(|&value| value != '_').map(decimal_source_digit).collect();
        let negative = text.starts_with('-');
        let digits = text.strip_prefix(['-', '+']).unwrap_or(&text);
        let normalized = digits.to_ascii_lowercase();
        if matches!(normalized.as_str(), "inf" | "infinity") {
            return Ok(Self { negative, coefficient: DecimalCoefficient::Infinity, exponent: 0 });
        }
        let nan = normalized.strip_prefix("snan").map(|payload| (true, payload))
            .or_else(|| normalized.strip_prefix("nan").map(|payload| (false, payload)));
        if let Some((signaling, payload)) = nan {
            if !payload.bytes().all(|value| value.is_ascii_digit()) {
                return Err(Self::invalid("ConversionSyntax"));
            }
            return Ok(Self { negative, exponent: 0,
                coefficient: DecimalCoefficient::Nan(signaling, payload.trim_start_matches('0').to_owned()) });
        }

        let (coefficient, exponent) = if let Some((value, exponent)) = digits.split_once(['e', 'E']) {
            if exponent.is_empty() || !exponent.strip_prefix(['-', '+']).unwrap_or(exponent).bytes().all(|x| x.is_ascii_digit()) {
                return Err(Self::invalid("ConversionSyntax"));
            }
            if exponent == "+" || exponent == "-" { return Err(Self::invalid("ConversionSyntax")); }
            (value, exponent.parse::<i128>().map_err(|_| Self::invalid("InvalidOperation"))?)
        } else {
            (digits, 0)
        };
        let (before, after) = coefficient.split_once('.').unwrap_or((coefficient, ""));
        if before.is_empty() && after.is_empty() || !before.bytes().chain(after.bytes()).all(|x| x.is_ascii_digit()) {
            return Err(Self::invalid("ConversionSyntax"));
        }
        let exponent = exponent.checked_sub(after.len() as i128).ok_or_else(|| Self::invalid("InvalidOperation"))?;
        let digits = format!("{before}{after}");
        let digits = digits.trim_start_matches('0');
        let adjusted = exponent.saturating_add(digits.len().saturating_sub(1) as i128);
        if exponent < -1999999999999999997 || adjusted > 999999999999999999 {
            return Err(Self::invalid("InvalidOperation"));
        }
        Ok(Self::finite(negative, Self::coefficient(digits), exponent))
    }

    fn nonzero(&self) -> bool {
        match &self.coefficient {
            DecimalCoefficient::Finite(value) => !value.is_zero(),
            _ => true,
        }
    }

    fn text(&self) -> String {
        let sign = if self.negative { "-" } else { "" };
        match &self.coefficient {
            DecimalCoefficient::Infinity => format!("{sign}Infinity"),
            DecimalCoefficient::Nan(signaling, payload) => {
                let name = if *signaling { "sNaN" } else { "NaN" };
                format!("{sign}{name}{payload}")
            }
            DecimalCoefficient::Finite(value) => {
                let digits = value.to_string();
                let point = self.exponent + digits.len() as i128;
                if self.exponent <= 0 && point > -6 {
                    if point <= 0 { return format!("{sign}0.{}{digits}", "0".repeat((-point) as usize)); }
                    if self.exponent == 0 { return format!("{sign}{digits}"); }
                    let (whole, fraction) = digits.split_at(point as usize);
                    format!("{sign}{whole}.{fraction}")
                } else {
                    let adjusted = point - 1;
                    if digits.len() > 1 { format!("{sign}{}.{}E{adjusted:+}", &digits[..1], &digits[1..]) }
                    else { format!("{sign}{digits}E{adjusted:+}") }
                }
            }
        }
    }

    fn round(negative: bool, mut coefficient: Int, mut exponent: i128) -> Result<Self, String> {
        if coefficient.is_zero() {
            return Ok(Self::finite(negative, coefficient, exponent.clamp(Self::TINY, Self::MAX_ADJUSTED)));
        }
        let digits = coefficient.to_string();
        let original_digits = digits.len() as i128;
        let cut = (original_digits - Self::PRECISION as i128).max(Self::TINY - exponent).max(0);
        if cut > 0 {
            let kept = (original_digits - cut).max(0) as usize;
            let mut kept_coefficient = Self::coefficient(&digits[..kept]);
            if cut <= original_digits {
                let discarded = &digits.as_bytes()[kept..];
                let odd = kept != 0 && digits.as_bytes()[kept - 1] & 1 != 0;
                if discarded[0] > b'5' || (discarded[0] == b'5'
                        && (odd || discarded[1..].iter().any(|&value| value != b'0'))) {
                    kept_coefficient = kept_coefficient.exact_add(&Int::exact_small(1));
                }
            }
            coefficient = kept_coefficient;
            exponent += cut;
        }
        let mut length = coefficient.to_string().len();
        if length > Self::PRECISION {
            coefficient = coefficient.exact_divmod(&Int::exact_small(10))?.0;
            exponent += 1;
            length -= 1;
        }
        if exponent + length as i128 - 1 > Self::MAX_ADJUSTED {
            return Err("decimal.Overflow: [<class 'decimal.Overflow'>]".to_owned());
        }
        Ok(Self::finite(negative, coefficient, exponent))
    }

    fn add_finite(&self, a: &Int, right: &Self, b: &Int, right_negative: bool) -> Result<Self, String> {
        if a.is_zero() && b.is_zero() {
            return Self::round(self.negative && right_negative, Int::exact_small(0), self.exponent.min(right.exponent));
        }
        let a_adjusted = self.exponent + a.to_string().len() as i128 - 1;
        let b_adjusted = right.exponent + b.to_string().len() as i128 - 1;
        let a_larger = b.is_zero() || (!a.is_zero() && a_adjusted >= b_adjusted);
        let (large, high, high_adjusted, high_negative, mut small, mut low, low_adjusted, low_negative) = if a_larger {
            (a, self.exponent, a_adjusted, self.negative, b, right.exponent, b_adjusted, right_negative)
        } else {
            (b, right.exponent, b_adjusted, right_negative, a, self.exponent, a_adjusted, self.negative)
        };
        let sticky;
        let clip = (high - 2).min((high_adjusted - Self::PRECISION as i128 - 2).max(Self::TINY - 2));
        if low < clip && (small.is_zero() || low_adjusted < clip) {
            // Only the sign of the discarded operand can affect a rounding tie.
            sticky = Int::exact_small(if small.is_zero() { 0 } else { 1 });
            small = &sticky;
            low = clip;
        }
        let exponent = high.min(low);
        let left = large.exact_mul(&Int::exact_pow10((high - exponent) as usize));
        let right = if small.is_zero() { Int::exact_small(0) } else { small.exact_mul(&Int::exact_pow10((low - exponent) as usize)) };
        let left = if high_negative { left.exact_neg() } else { left };
        let right = if low_negative { right.exact_neg() } else { right };
        let result = left.exact_add(&right);
        let negative = result.is_negative();
        Self::round(negative, if negative { result.exact_neg() } else { result }, exponent)
    }

    fn binary(&self, right: &Self, operation: u8) -> Result<Self, String> {
        use DecimalCoefficient::*;
        if matches!(&self.coefficient, Nan(true, _)) || matches!(&right.coefficient, Nan(true, _)) {
            return Err(Self::invalid("InvalidOperation"));
        }
        if matches!(&self.coefficient, Nan(_, _)) { return Ok(self.clone()); }
        if matches!(&right.coefficient, Nan(_, _)) { return Ok(right.clone()); }
        let right_negative = right.negative ^ (operation == 1);
        let infinity = |negative| Ok(Self { negative, coefficient: Infinity, exponent: 0 });
        if operation == 2 {
            return match (&self.coefficient, &right.coefficient) {
                (Finite(left), Finite(right_value)) => Self::round(self.negative ^ right.negative,
                    left.exact_mul(right_value), self.exponent + right.exponent),
                _ if !self.nonzero() || !right.nonzero() => Err(Self::invalid("InvalidOperation")),
                _ => infinity(self.negative ^ right.negative),
            };
        }
        match (&self.coefficient, &right.coefficient) {
            (Infinity, Infinity) if self.negative != right_negative => Err(Self::invalid("InvalidOperation")),
            (Infinity, _) => infinity(self.negative),
            (_, Infinity) => infinity(right_negative),
            (Finite(left), Finite(right_value)) => self.add_finite(left, right, right_value, right_negative),
            _ => unreachable!(),
        }
    }

    fn compare(&self, right: &Self, operation: u8) -> Result<bool, String> {
        use DecimalCoefficient::*;
        use std::cmp::Ordering::{Equal, Greater, Less};
        if matches!(&self.coefficient, Nan(true, _)) || matches!(&right.coefficient, Nan(true, _)) {
            return Err(Self::invalid("InvalidOperation"));
        }
        if matches!(&self.coefficient, Nan(_, _)) || matches!(&right.coefficient, Nan(_, _)) {
            return if operation < 2 { Ok(operation == 1) } else { Err(Self::invalid("InvalidOperation")) };
        }
        let order = if !self.nonzero() && !right.nonzero() {
            Equal
        } else if self.negative != right.negative {
            if self.negative { Less } else { Greater }
        } else {
            let magnitude = match (&self.coefficient, &right.coefficient) {
                (Infinity, Infinity) => Equal,
                (Infinity, _) => Greater,
                (_, Infinity) => Less,
                (Finite(a), Finite(b)) => {
                    if a.is_zero() || b.is_zero() { a.cmp(b) }
                    else {
                        let (a, b) = (a.to_string(), b.to_string());
                        let length = a.len().max(b.len());
                        (self.exponent + a.len() as i128).cmp(&(right.exponent + b.len() as i128))
                            .then_with(|| a.bytes().chain(std::iter::repeat(b'0'))
                                .zip(b.bytes().chain(std::iter::repeat(b'0'))).take(length)
                                .find_map(|(left, right)| {
                                    let order = left.cmp(&right);
                                    (order != Equal).then_some(order)
                                }).unwrap_or(Equal))
                    }
                }
                _ => unreachable!(),
            };
            if self.negative { magnitude.reverse() } else { magnitude }
        };
        Ok(match operation {
            0 => order == Equal, 1 => order != Equal, 2 => order == Less,
            3 => order != Greater, 4 => order == Greater, _ => order != Less,
        })
    }
}
