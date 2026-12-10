// Adapted from CPython 3.14 Modules/mathmodule.c (math_fsum, math_nextafter_impl, and m_remainder).
// Copyright (c) 2001-2026 Python Software Foundation. All rights reserved.
// Distributed under the Python Software Foundation License, Version 2.
// See py2fastrust/stdlib/PYTHON_LICENSE.txt.

// Error-free summation, followed by one nearest-even rounding of the expansion.
#[derive(Default)]
struct MathFsum {
    partials: Vec<f64>,
    infinity: f64,
    special: f64,
}
fn math_fsum_push(acc: &mut MathFsum, mut x: f64) -> Result<(), &'static str> {
    let original = x;
    let mut count = 0;
    for j in 0..acc.partials.len() {
        let mut y = acc.partials[j];
        if x.abs() < y.abs() {
            std::mem::swap(&mut x, &mut y);
        }
        let high = x + y;
        let low = y - (high - x);
        if low != 0.0 {
            acc.partials[count] = low;
            count += 1;
        }
        x = high;
    }
    acc.partials.truncate(count);
    if x != 0.0 {
        if !x.is_finite() {
            if original.is_finite() {
                return Err("OverflowError: intermediate overflow in fsum");
            }
            if original.is_infinite() {
                acc.infinity += original;
            }
            acc.special += original;
            acc.partials.clear();
        } else {
            acc.partials.push(x);
        }
    }
    Ok(())
}

fn math_fsum_finish(mut acc: MathFsum) -> Result<f64, &'static str> {
    if acc.special != 0.0 {
        if acc.infinity.is_nan() {
            return Err("ValueError: -inf + inf in fsum");
        }
        return Ok(acc.special);
    }
    let mut high = acc.partials.pop().unwrap_or(0.0);
    let mut low = 0.0;
    while let Some(y) = acc.partials.pop() {
        let x = high;
        high = x + y;
        low = y - (high - x);
        if low != 0.0 {
            break;
        }
    }
    if acc.partials.last().map_or(false, |&last| {
        (low < 0.0 && last < 0.0) || (low > 0.0 && last > 0.0)
    }) {
        let twice = low * 2.0;
        let rounded = high + twice;
        if rounded - high == twice {
            high = rounded;
        }
    }
    Ok(high)
}

fn math_nextafter(x: f64, y: f64, steps: Option<u64>) -> f64 {
    let Some(steps) = steps else {
        if y.is_nan() || x == y {
            return y;
        }
        if x.is_nan() {
            return x;
        }
        if x == 0.0 {
            return f64::from_bits((y.to_bits() & (1 << 63)) | 1);
        }
        let bits = x.to_bits();
        return f64::from_bits(if (x < y) == (x > 0.0) { bits + 1 } else { bits - 1 });
    };
    if steps == 0 {
        return x;
    }
    if x.is_nan() {
        return x;
    }
    if y.is_nan() || x == y {
        return y;
    }
    let sign = 1u64 << 63;
    let a = x.to_bits();
    let b = y.to_bits();
    let ax = a & !sign;
    let ay = b & !sign;
    if (a ^ b) & sign != 0 {
        if ax + ay <= steps {
            y
        } else if ax < steps {
            f64::from_bits((b & sign) | (steps - ax))
        } else {
            f64::from_bits((a & sign) | (ax - steps))
        }
    } else if ax > ay {
        if steps >= ax - ay {
            y
        } else {
            f64::from_bits((a & sign) | (ax - steps))
        }
    } else if steps >= ay - ax {
        y
    } else {
        f64::from_bits((a & sign) | (ax + steps))
    }
}

fn math_remainder(x: f64, y: f64) -> Result<f64, &'static str> {
    if x.is_finite() && y.is_finite() {
        if y == 0.0 {
            return Err("ValueError: math domain error");
        }
        let dividend = x.abs();
        let divisor = y.abs();
        let remainder = dividend % divisor;
        // Comparing with the complement avoids rounding half a subnormal divisor.
        let complement = divisor - remainder;
        let rounded = if remainder < complement {
            remainder
        } else if remainder > complement {
            -complement
        } else {
            // Reduce half the exact lower multiple to find its parity.
            remainder - 2.0 * ((0.5 * (dividend - remainder)) % divisor)
        };
        return Ok(1.0_f64.copysign(x) * rounded);
    }
    if x.is_nan() {
        return Ok(x);
    }
    if y.is_nan() {
        return Ok(y);
    }
    if x.is_infinite() {
        return Err("ValueError: math domain error");
    }
    Ok(x)
}
