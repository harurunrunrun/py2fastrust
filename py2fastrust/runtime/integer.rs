// The generator supplies INT_BITS: 64, 128, or 0 (arbitrary precision).
// Magnitudes use base 2^32. A canonical small representation avoids allocations.
#[derive(Debug, PartialEq, Eq)]
struct Int(IntRepr);

impl Clone for Int {
    // Preserve the allocation-free small-value path in large generated modules.
    #[inline(always)]
    fn clone(&self) -> Self {
        match &self.0 {
            IntRepr::Small(value) => Self(IntRepr::Small(*value)),
            IntRepr::Big { negative, digits } => Self(IntRepr::Big {
                negative: *negative,
                digits: digits.clone(),
            }),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum IntRepr {
    Small(i128),
    Big { negative: bool, digits: std::rc::Rc<IntMagnitude> },
}

type IntDivisionCache = std::cell::OnceCell<Box<std::cell::OnceCell<Vec<u32>>>>;

#[derive(Debug)]
struct IntMagnitude {
    words: Vec<u32>,
    division: IntDivisionCache,
}
impl IntMagnitude {
    fn new(words: Vec<u32>) -> Self {
        Self { words, division: std::cell::OnceCell::new() }
    }
}
impl Clone for IntMagnitude {
    fn clone(&self) -> Self { Self::new(self.words.clone()) }
}
impl PartialEq for IntMagnitude {
    fn eq(&self, other: &Self) -> bool { self.words == other.words }
}
impl Eq for IntMagnitude {}
impl std::hash::Hash for IntMagnitude {
    fn hash<H: std::hash::Hasher>(&self, state: &mut H) { std::hash::Hash::hash(&self.words, state); }
}
impl std::ops::Deref for IntMagnitude {
    type Target = Vec<u32>;
    fn deref(&self) -> &Vec<u32> { &self.words }
}
impl std::ops::DerefMut for IntMagnitude {
    fn deref_mut(&mut self) -> &mut Vec<u32> {
        self.division.take();
        &mut self.words
    }
}

impl Int {
    fn from_i128(value: i128) -> Self {
        Self(IntRepr::Small(if INT_BITS == 64 {
            value as i64 as i128
        } else {
            value
        }))
    }

    fn exact_small(value: i128) -> Self {
        Self(IntRepr::Small(value))
    }

    fn trim(digits: &mut Vec<u32>) {
        while digits.last() == Some(&0) {
            digits.pop();
        }
    }

    fn magnitude(&self) -> std::borrow::Cow<'_, [u32]> {
        match &self.0 {
            IntRepr::Big { digits, .. } => std::borrow::Cow::Borrowed(digits.as_slice()),
            IntRepr::Small(value) => {
                let mut n = value.unsigned_abs();
                let mut result = Vec::new();
                while n != 0 {
                    result.push(n as u32);
                    n >>= 32;
                }
                std::borrow::Cow::Owned(result)
            }
        }
    }

    fn small_parts(negative: bool, digits: &[u32]) -> Option<i128> {
        if digits.len() <= 4 {
            let mut n = 0u128;
            for &limb in digits.iter().rev() {
                n = (n << 32) | limb as u128;
            }
            if n == 0 {
                return Some(0);
            }
            if negative && n <= 1u128 << 127 {
                return Some((0u128.wrapping_sub(n)) as i128);
            }
            if !negative && n <= i128::MAX as u128 {
                return Some(n as i128);
            }
        }
        None
    }

    fn exact_parts(negative: bool, mut digits: Vec<u32>) -> Self {
        Self::trim(&mut digits);
        if let Some(value) = Self::small_parts(negative, &digits) {
            return Self::exact_small(value);
        }
        Self(IntRepr::Big { negative, digits: std::rc::Rc::new(IntMagnitude::new(digits)) })
    }

    fn shared_parts(negative: bool, mut digits: std::rc::Rc<IntMagnitude>) -> Self {
        if digits.last() == Some(&0) {
            Self::trim(std::rc::Rc::<IntMagnitude>::make_mut(&mut digits));
        }
        if let Some(value) = Self::small_parts(negative, &digits) {
            return Self::exact_small(value);
        }
        Self(IntRepr::Big { negative, digits })
    }

    fn parts(negative: bool, digits: Vec<u32>) -> Self {
        if INT_BITS == 0 {
            return Self::exact_parts(negative, digits);
        }
        Self::bounded_parts(negative, &digits)
    }

    fn bounded_parts(negative: bool, digits: &[u32]) -> Self {
        let count = (INT_BITS / 32) as usize;
        let mut n = 0u128;
        for &limb in digits.iter().take(count).rev() {
            n = (n << 32) | limb as u128;
        }
        if negative {
            n = 0u128.wrapping_sub(n);
        }
        Self::from_i128(n as i128)
    }

    fn normalized(self) -> Self {
        if INT_BITS == 0 {
            return self;
        }
        match self.0 {
            IntRepr::Small(n) => Self::from_i128(n),
            IntRepr::Big { negative, digits } => Self::bounded_parts(negative, &digits),
        }
    }

    fn is_zero(&self) -> bool {
        matches!(self.0, IntRepr::Small(0))
    }
    fn is_negative(&self) -> bool {
        match &self.0 {
            IntRepr::Small(n) => *n < 0,
            IntRepr::Big { negative, .. } => *negative,
        }
    }
    fn to_i128(&self) -> Option<i128> {
        if let IntRepr::Small(n) = self.0 {
            Some(n)
        } else {
            None
        }
    }
    fn to_usize(&self) -> Option<usize> {
        self.to_i128().and_then(|n| usize::try_from(n).ok())
    }

    // Power-of-two conversion visits the limbs directly, without a fixed-width
    // intermediate or quadratic repeated division. The sign is kept separate
    // from the magnitude so that fixed-width MIN formats correctly as well.
    fn unsigned_radix(&self, base: u32, upper: bool) -> String {
        if base == 10 {
            return self.to_string().trim_start_matches('-').to_string();
        }
        if base == 2 {
            if let IntRepr::Big { digits, .. } = &self.0 {
                return Self::binary_words(digits);
            }
        }
        let step = match base {
            2 => 1,
            8 => 3,
            16 => 4,
            _ => unreachable!("unsupported integer output radix"),
        };
        let alphabet = if upper {
            b"0123456789ABCDEF"
        } else {
            b"0123456789abcdef"
        };
        let bits = self.bit_length();
        if bits == 0 {
            return "0".into();
        }
        let magnitude = self.magnitude();
        let count = (bits + step - 1) / step;
        let mut output = String::with_capacity(count);
        for index in (0..count).rev() {
            let bit = index * step;
            let limb = bit / 32;
            let mut value = magnitude[limb] as u64;
            if limb + 1 < magnitude.len() {
                value |= (magnitude[limb + 1] as u64) << 32;
            }
            let digit = (value >> (bit % 32)) & (base - 1) as u64;
            output.push(alphabet[digit as usize] as char);
        }
        output
    }

    fn binary_words(digits: &[u32]) -> String {
        const BYTES: [[u8; 8]; 256] = {
            let mut result = [[b'0'; 8]; 256];
            let mut value = 0;
            while value < result.len() {
                let mut bit = 0;
                while bit < 8 {
                    result[value][7 - bit] += ((value >> bit) & 1) as u8;
                    bit += 1;
                }
                value += 1;
            }
            result
        };
        let (&top, lower) = digits.split_last().expect("nonzero integer");
        let skipped = top.leading_zeros() as usize;
        let mut ascii = Vec::with_capacity(digits.len() * 32 - skipped);
        let leading = top.to_be_bytes();
        let first = skipped / 8;
        ascii.extend_from_slice(&BYTES[leading[first] as usize][skipped % 8..]);
        for &byte in &leading[first + 1..] {
            ascii.extend_from_slice(&BYTES[byte as usize]);
        }
        for word in lower.iter().rev() {
            for byte in word.to_be_bytes() {
                ascii.extend_from_slice(&BYTES[byte as usize]);
            }
        }
        // SAFETY: Every byte is selected from BYTES, which contains only ASCII digits.
        unsafe { String::from_utf8_unchecked(ascii) }
    }

    fn radix(&self, base: u32, upper: bool) -> String {
        let digits = self.unsigned_radix(base, upper);
        if self.is_negative() {
            "-".to_string() + &digits
        } else {
            digits
        }
    }

    fn format_digit(character: char) -> Option<usize> {
        if character.is_ascii_digit() {
            return Some((character as u8 - b'0') as usize);
        }
        // Unicode 16.0 decimal ranges, generated from CPython unicodedata.
        const RANGES: &[(u32, u32)] = &[
            (1632, 1641),
            (1776, 1785),
            (1984, 1993),
            (2406, 2415),
            (2534, 2543),
            (2662, 2671),
            (2790, 2799),
            (2918, 2927),
            (3046, 3055),
            (3174, 3183),
            (3302, 3311),
            (3430, 3439),
            (3558, 3567),
            (3664, 3673),
            (3792, 3801),
            (3872, 3881),
            (4160, 4169),
            (4240, 4249),
            (6112, 6121),
            (6160, 6169),
            (6470, 6479),
            (6608, 6617),
            (6784, 6793),
            (6800, 6809),
            (6992, 7001),
            (7088, 7097),
            (7232, 7241),
            (7248, 7257),
            (42528, 42537),
            (43216, 43225),
            (43264, 43273),
            (43472, 43481),
            (43504, 43513),
            (43600, 43609),
            (44016, 44025),
            (65296, 65305),
            (66720, 66729),
            (68912, 68921),
            (68928, 68937),
            (69734, 69743),
            (69872, 69881),
            (69942, 69951),
            (70096, 70105),
            (70384, 70393),
            (70736, 70745),
            (70864, 70873),
            (71248, 71257),
            (71360, 71369),
            (71376, 71395),
            (71472, 71481),
            (71904, 71913),
            (72016, 72025),
            (72688, 72697),
            (72784, 72793),
            (73040, 73049),
            (73120, 73129),
            (73552, 73561),
            (90416, 90425),
            (92768, 92777),
            (92864, 92873),
            (93008, 93017),
            (93552, 93561),
            (118000, 118009),
            (120782, 120831),
            (123200, 123209),
            (123632, 123641),
            (124144, 124153),
            (124401, 124410),
            (125264, 125273),
            (130032, 130041),
        ];
        let code = character as u32;
        let index = RANGES.partition_point(|(_, end)| *end < code);
        RANGES
            .get(index)
            .filter(|(start, _)| *start <= code)
            .map(|(start, _)| ((code - *start) % 10) as usize)
    }

    // Integer presentation types of Python's format specification language.
    // Floating presentation types are delegated to the VM's float formatter.
    fn format_integer(&self, spec: &str) -> Result<Option<String>, String> {
        if spec.is_empty() {
            return Ok(Some(self.to_string()));
        }
        let chars: Vec<char> = spec.chars().collect();
        let mut index = 0;
        let mut fill = ' ';
        let mut align = '>';
        let mut explicit_fill = false;
        let mut explicit_align = false;
        if chars.len() > 1 && "<>=^".contains(chars[1]) {
            fill = chars[0];
            align = chars[1];
            explicit_fill = true;
            explicit_align = true;
            index = 2;
        } else if "<>=^".contains(chars[0]) {
            align = chars[0];
            explicit_align = true;
            index = 1;
        }
        let mut sign = None;
        if index < chars.len() && "+- ".contains(chars[index]) {
            sign = Some(chars[index]);
            index += 1;
        }
        let zero_coercion = index < chars.len() && chars[index] == 'z';
        if zero_coercion {
            index += 1;
        }
        let alternate = index < chars.len() && chars[index] == '#';
        if alternate {
            index += 1;
        }
        if index < chars.len() && chars[index] == '0' {
            if !explicit_fill {
                fill = '0';
            }
            if !explicit_align {
                align = '=';
            }
            index += 1;
        }
        let mut width = 0usize;
        while index < chars.len() && Self::format_digit(chars[index]).is_some() {
            width = width
                .checked_mul(10)
                .and_then(|n| n.checked_add(Self::format_digit(chars[index]).unwrap()))
                .filter(|n| *n <= isize::MAX as usize)
                .ok_or("ValueError: Too many decimal digits in format string")?;
            index += 1;
        }
        let both_groups = |first: char, next: Option<&char>| {
            next.is_some_and(|next| ",_".contains(*next) && *next != first)
        };
        let mut grouping = None;
        if index < chars.len() && ",_".contains(chars[index]) {
            grouping = Some(chars[index]);
            index += 1;
            if both_groups(chars[index - 1], chars.get(index)) {
                return Err("ValueError: Cannot specify both ',' and '_'.".into());
            }
        }
        let mut precision = false;
        let mut fractional_grouping = None;
        if index < chars.len() && chars[index] == '.' {
            index += 1;
            let start = index;
            while index < chars.len() && Self::format_digit(chars[index]).is_some() {
                index += 1;
            }
            precision = index > start;
            if index < chars.len() && ",_".contains(chars[index]) {
                fractional_grouping = Some(chars[index]);
                index += 1;
                if both_groups(chars[index - 1], chars.get(index)) {
                    return Err("ValueError: Cannot specify both ',' and '_'.".into());
                }
            } else if index == start {
                return Err("ValueError: Format specifier missing precision".into());
            }
        }
        let kind = if index == chars.len() {
            'd'
        } else if index + 1 == chars.len() {
            chars[index]
        } else {
            return Err("ValueError: Invalid format specifier for object of type 'int'".into());
        };
        // Generic grouping validation precedes every type-specific check (formatter_unicode.c).
        if let Some(separator) = grouping {
            if !("deEfFgG%".contains(kind) || (separator == '_' && "boxX".contains(kind))) {
                return Err(format!("ValueError: Cannot specify '{}' with '{}'.", separator, kind));
            }
        }
        if let Some(separator) = fractional_grouping.filter(|_| kind == 'n') {
            return Err(format!("ValueError: Cannot specify '{}' with 'n'.", separator));
        }
        if "eEfFgG%".contains(kind) {
            return Ok(None);
        }
        if !"bcdoxXn".contains(kind) {
            // unknown_presentation_type: printable ASCII as is, other codes as \x<hex>.
            return Err(format!(
                "ValueError: Unknown format code '{}' for object of type 'int'",
                (if (33..128).contains(&(kind as u32)){kind.to_string()}else{format!("\\x{:x}",kind as u32)})
            ));
        }
        if zero_coercion {
            return Err(
                "ValueError: Negative zero coercion (z) not allowed in integer format specifier"
                    .into(),
            );
        }
        if precision {
            return Err("ValueError: Precision not allowed in integer format specifier".into());
        }
        if let Some(separator) = grouping {
            if kind == 'n' || kind == 'c' || (separator == ',' && kind != 'd') {
                return Err(format!(
                    "ValueError: Cannot specify '{}' with '{}'.",
                    separator, kind
                ));
            }
        }
        let mut prefix = String::new();
        let mut digits = if kind == 'c' {
            if sign.is_some() || alternate {
                return Err("ValueError: Sign or alternate form not allowed with integer format specifier 'c'".into());
            }
            let value = self
                .to_i128()
                .and_then(|n| u32::try_from(n).ok())
                .filter(|number|*number<0x110000)
                .ok_or("OverflowError: %c arg not in range(0x110000)")?;
            if (0xd800..=0xdfff).contains(&value){return Err("NotImplementedError: unpaired Unicode surrogates are not supported".into());}
            let value=char::from_u32(value).unwrap();
            value.to_string()
        } else {
            let base = match kind {
                'b' => 2,
                'o' => 8,
                'x' | 'X' => 16,
                _ => 10,
            };
            if self.is_negative() {
                prefix.push('-');
            } else if sign == Some('+') || sign == Some(' ') {
                prefix.push(sign.unwrap());
            }
            if alternate {
                prefix.push_str(match kind {
                    'b' => "0b",
                    'o' => "0o",
                    'x' => "0x",
                    'X' => "0X",
                    _ => "",
                });
            }
            self.unsigned_radix(base, kind == 'X')
        };
        let group = if kind == 'd' { 3 } else { 4 };
        if fill == '0' && align == '=' && grouping.is_some() {
            let target = width.saturating_sub(prefix.len());
            let mut low = digits.len();
            let mut high = target.max(low);
            while low < high {
                let middle = low + (high - low) / 2;
                if middle.saturating_add(middle.saturating_sub(1) / group) < target {
                    low = middle + 1;
                } else {
                    high = middle;
                }
            }
            if low > digits.len() {
                let mut padded = String::new();
                padded
                    .try_reserve(low)
                    .map_err(|_| "MemoryError: integer format is too large")?;
                padded.extend(std::iter::repeat_n('0', low - digits.len()));
                padded.push_str(&digits);
                digits = padded;
            }
        }
        if let Some(separator) = grouping {
            let mut grouped = String::new();
            grouped
                .try_reserve(digits.len().saturating_mul(2))
                .map_err(|_| "MemoryError: integer format is too large")?;
            for (index, byte) in digits.bytes().enumerate() {
                if index > 0 && (digits.len() - index) % group == 0 {
                    grouped.push(separator);
                }
                grouped.push(byte as char);
            }
            digits = grouped;
        }
        let length = prefix.chars().count() + digits.chars().count();
        let padding = width.saturating_sub(length);
        let capacity = prefix
            .len()
            .checked_add(digits.len())
            .and_then(|n| {
                padding
                    .checked_mul(fill.len_utf8())
                    .and_then(|p| n.checked_add(p))
            })
            .ok_or("MemoryError: integer format is too large")?;
        let mut output = String::new();
        output
            .try_reserve(capacity)
            .map_err(|_| "MemoryError: integer format is too large")?;
        let (before, between, after) = match align {
            '<' => (0, 0, padding),
            '^' => (padding / 2, 0, padding - padding / 2),
            '=' => (0, padding, 0),
            _ => (padding, 0, 0),
        };
        output.extend(std::iter::repeat_n(fill, before));
        output.push_str(&prefix);
        output.extend(std::iter::repeat_n(fill, between));
        output.push_str(&digits);
        output.extend(std::iter::repeat_n(fill, after));
        Ok(Some(output))
    }
    #[inline(always)]
    fn bit_length(&self) -> usize {
        match &self.0 {
            IntRepr::Small(n) => 128 - n.unsigned_abs().leading_zeros() as usize,
            IntRepr::Big { digits, .. } => Self::nat_bits(digits),
        }
    }
    #[inline(always)]
    fn bit_count(&self) -> usize {
        match &self.0 {
            IntRepr::Small(n) => n.unsigned_abs().count_ones() as usize,
            IntRepr::Big { digits, .. } => Self::popcount_pairs(digits),
        }
    }
    // Population count of 32-bit words, two words per 64-bit count.
    #[inline(always)]
    fn popcount_pairs(words: &[u32]) -> usize {
        let mut pairs = words.chunks_exact(2);
        let mut total: usize = pairs.by_ref().map(|pair| ((pair[0] as u64) | ((pair[1] as u64) << 32)).count_ones() as usize).sum();
        if let [last] = pairs.remainder() { total += last.count_ones() as usize; }
        total
    }

    fn nat_bits(a: &[u32]) -> usize {
        a.last()
            .map_or(0, |n| (a.len() - 1) * 32 + 32 - n.leading_zeros() as usize)
    }
    fn nat_cmp(a: &[u32], b: &[u32]) -> std::cmp::Ordering {
        a.len()
            .cmp(&b.len())
            .then_with(|| a.iter().rev().cmp(b.iter().rev()))
    }
    fn nat_add(a: &[u32], b: &[u32]) -> Vec<u32> {
        let mut out = Vec::with_capacity(a.len().max(b.len()) + 1);
        let mut carry = 0u64;
        for i in 0..a.len().max(b.len()) {
            let n = a.get(i).copied().unwrap_or(0) as u64
                + b.get(i).copied().unwrap_or(0) as u64
                + carry;
            out.push(n as u32);
            carry = n >> 32;
        }
        if carry != 0 {
            out.push(carry as u32);
        }
        out
    }
    fn nat_sub(a: &[u32], b: &[u32]) -> Vec<u32> {
        debug_assert!(Self::nat_cmp(a, b) != std::cmp::Ordering::Less);
        let mut out = Vec::with_capacity(a.len());
        let mut borrow = 0u64;
        for (i, &limb) in a.iter().enumerate() {
            let rhs = b.get(i).copied().unwrap_or(0) as u64 + borrow;
            out.push((limb as u64).wrapping_sub(rhs) as u32);
            borrow = u64::from((limb as u64) < rhs);
        }
        Self::trim(&mut out);
        out
    }
    fn nat_add_shifted(out: &mut [u32], value: &[u32], shift: usize) {
        let mut carry = 0u64;
        for (i, &word) in value.iter().enumerate() {
            let sum = out[shift + i] as u64 + word as u64 + carry;
            out[shift + i] = sum as u32;
            carry = sum >> 32;
        }
        let mut i = shift + value.len();
        while carry != 0 {
            let sum = out[i] as u64 + carry;
            out[i] = sum as u32;
            carry = sum >> 32;
            i += 1;
        }
    }
    fn nat_mul(mut a: &[u32], mut b: &[u32]) -> Vec<u32> {
        while a.last() == Some(&0) { a = &a[..a.len() - 1]; }
        while b.last() == Some(&0) { b = &b[..b.len() - 1]; }
        if a.is_empty() || b.is_empty() {
            return Vec::new();
        }
        if a.len() == b.len() && a.as_ptr() == b.as_ptr() {
            return Self::nat_square(a);
        }
        let shorter = a.len().min(b.len());
        let longer = a.len().max(b.len());
        if Self::nat_ntt_fits(a.len(), b.len()) {
            return Self::nat_mul_ntt(a, b);
        }
        if shorter >= 80 && longer - shorter > shorter {
            let (long, short) = if a.len() >= b.len() { (a, b) } else { (b, a) };
            let mut out = vec![0u32; a.len() + b.len() + 1];
            for (block, chunk) in long.chunks(shorter).enumerate() {
                let part = Self::nat_mul(chunk, short);
                Self::nat_add_shifted(&mut out, &part, block * shorter);
            }
            Self::trim(&mut out);
            return out;
        }
        if shorter >= 80 && longer - shorter <= shorter {
            let split = longer / 2;
            let (a0, a1) = a.split_at(split);
            let (b0, b1) = b.split_at(split);
            let low = Self::nat_mul(a0, b0);
            let high = Self::nat_mul(a1, b1);
            let sum_a = Self::nat_add(a0, a1);
            let sum_b = Self::nat_add(b0, b1);
            let cross = Self::nat_mul(&sum_a, &sum_b);
            let cross = Self::nat_sub(&cross, &low);
            let cross = Self::nat_sub(&cross, &high);
            let mut out = vec![0u32; a.len() + b.len() + 1];
            Self::nat_add_shifted(&mut out, &low, 0);
            Self::nat_add_shifted(&mut out, &cross, split);
            Self::nat_add_shifted(&mut out, &high, 2 * split);
            Self::trim(&mut out);
            return out;
        }
        Self::nat_mul_basecase(a, b)
    }
    // Exact three-prime NTT product. Each coefficient is below
    // min(len) * 2^64 < 2^85 < 998244353 * 167772161 * 469762049.
    fn nat_mul_ntt(a: &[u32], b: &[u32]) -> Vec<u32> {
        fn power<const P: u32>(mut base: u32, mut exponent: u32) -> u32 {
            let mut result = 1u64;
            while exponent != 0 {
                if exponent & 1 != 0 { result = result * base as u64 % P as u64; }
                base = (base as u64 * base as u64 % P as u64) as u32;
                exponent >>= 1;
            }
            result as u32
        }
        fn transform<const P: u32>(values: &mut [u32], invert: bool) {
            let n = values.len();
            let mut j = 0;
            for i in 1..n {
                let mut bit = n >> 1;
                while j & bit != 0 { j ^= bit; bit >>= 1; }
                j |= bit;
                if i < j { values.swap(i, j); }
            }
            // One table of n-th roots; a stage of length L reads every (n/L)-th entry.
            let mut root = power::<P>(3, (P - 1) / n as u32);
            if invert { root = power::<P>(root, P - 2); }
            let mut table = Vec::with_capacity(n / 2);
            let mut current = 1u64;
            for _ in 0..n / 2 { table.push(current as u32); current = current * root as u64 % P as u64; }
            let mut roots: Vec<u32> = Vec::with_capacity(n / 2);
            let mut length = 2;
            while length <= n {
                let half = length / 2;
                roots.clear();
                roots.extend(table.iter().step_by(n / length).take(half));
                for block in values.chunks_exact_mut(length) {
                    let (low, high) = block.split_at_mut(half);
                    for ((x, y), &w) in low.iter_mut().zip(high.iter_mut()).zip(&roots) {
                        let u = *x;
                        let v = (*y as u64 * w as u64 % P as u64) as u32;
                        let sum = u + v;
                        *x = if sum >= P { sum - P } else { sum };
                        *y = if u >= v { u - v } else { u + P - v };
                    }
                }
                length <<= 1;
            }
            if invert {
                let scale = power::<P>(n as u32 % P, P - 2) as u64;
                for value in values.iter_mut() { *value = (*value as u64 * scale % P as u64) as u32; }
            }
        }
        fn residues<const P: u32>(a: &[u32], b: &[u32], size: usize) -> Vec<u32> {
            let mut left: Vec<u32> = a.iter().map(|&x| x % P).collect();
            left.resize(size, 0);
            transform::<P>(&mut left, false);
            if a.as_ptr() == b.as_ptr() && a.len() == b.len() {
                for x in left.iter_mut() { *x = (*x as u64 * *x as u64 % P as u64) as u32; }
            } else {
                let mut right: Vec<u32> = b.iter().map(|&x| x % P).collect();
                right.resize(size, 0);
                transform::<P>(&mut right, false);
                for (x, &y) in left.iter_mut().zip(&right) { *x = (*x as u64 * y as u64 % P as u64) as u32; }
            }
            transform::<P>(&mut left, true);
            left
        }
        const P1: u32 = 998_244_353;
        const P2: u32 = 167_772_161;
        const P3: u32 = 469_762_049;
        let count = a.len() + b.len() - 1;
        let size = count.next_power_of_two();
        let (r1, r2, r3) = (residues::<P1>(a, b, size), residues::<P2>(a, b, size), residues::<P3>(a, b, size));
        let inverse_p1_mod_p2 = power::<P2>(P1 % P2, P2 - 2) as u64;
        let p12 = P1 as u64 * P2 as u64;
        let inverse_p12_mod_p3 = power::<P3>((p12 % P3 as u64) as u32, P3 - 2) as u64;
        let mut out = Vec::with_capacity(count + 4);
        let mut carry = 0u128;
        for i in 0..count {
            let (x1, x2, x3) = (r1[i] as u64, r2[i] as u64, r3[i] as u64);
            let t = (x2 + P2 as u64 - x1 % P2 as u64) % P2 as u64 * inverse_p1_mod_p2 % P2 as u64;
            let x12 = x1 + P1 as u64 * t;
            let u = (x3 + P3 as u64 - x12 % P3 as u64) % P3 as u64 * inverse_p12_mod_p3 % P3 as u64;
            let value = x12 as u128 + p12 as u128 * u as u128 + carry;
            out.push(value as u32);
            carry = value >> 32;
        }
        while carry != 0 { out.push(carry as u32); carry >>= 32; }
        Self::trim(&mut out);
        out
    }
    fn nat_ntt_fits(a: usize, b: usize) -> bool {
        a.min(b) >= 12288 && a.min(b) < (1 << 21) && a + b <= (1 << 23)
    }
    // Schoolbook product on 64-bit limbs: a quarter of the 32-bit multiplications.
    fn nat_mul_basecase(a: &[u32], b: &[u32]) -> Vec<u32> {
        fn wide(value: &[u32]) -> Vec<u64> {
            value.chunks(2).map(|pair| pair[0] as u64 | (pair.get(1).copied().unwrap_or(0) as u64) << 32).collect()
        }
        let (x, y) = (wide(a), wide(b));
        let mut product = vec![0u64; x.len() + y.len()];
        for (i, &left) in x.iter().enumerate() {
            let mut carry = 0u128;
            for (word, &right) in product[i..i + y.len()].iter_mut().zip(&y) {
                let n = left as u128 * right as u128 + *word as u128 + carry;
                *word = n as u64;
                carry = n >> 64;
            }
            product[i + y.len()] = carry as u64;
        }
        let mut out = Vec::with_capacity(product.len() * 2);
        for word in product {
            out.push(word as u32);
            out.push((word >> 32) as u32);
        }
        Self::trim(&mut out);
        out
    }

    fn nat_square(mut a: &[u32]) -> Vec<u32> {
        while a.last() == Some(&0) { a = &a[..a.len() - 1]; }
        if a.is_empty() { return Vec::new(); }
        let n = a.len();
        let size = n.checked_mul(2).and_then(|value| value.checked_add(1)).expect("integer limb count overflow");
        if Self::nat_ntt_fits(n, n) {
            return Self::nat_mul_ntt(a, a);
        }
        if n >= 160 {
            let split = n / 2;
            let (a0, a1) = a.split_at(split);
            let low = Self::nat_square(a0);
            let high = Self::nat_square(a1);
            let sum = Self::nat_add(a0, a1);
            let cross = Self::nat_square(&sum);
            let cross = Self::nat_sub(&cross, &low);
            let cross = Self::nat_sub(&cross, &high);
            let mut out = vec![0; size];
            Self::nat_add_shifted(&mut out, &low, 0);
            Self::nat_add_shifted(&mut out, &cross, split);
            Self::nat_add_shifted(&mut out, &high, split * 2);
            Self::trim(&mut out);
            return out;
        }
        Self::nat_mul_basecase(a, a)
    }
    fn nat_shl(a: &[u32], shift: usize) -> Vec<u32> {
        if a.is_empty() {
            return Vec::new();
        }
        let words = shift / 32;
        let bits = shift % 32;
        let mut out = vec![0u32; words];
        out.reserve(a.len() + 1);
        let mut carry = 0u64;
        for &x in a {
            let n = ((x as u64) << bits) | carry;
            out.push(n as u32);
            carry = n >> 32;
        }
        if carry != 0 {
            out.push(carry as u32);
        }
        out
    }
    fn nat_shr(a: &[u32], shift: usize) -> Vec<u32> {
        let words = shift / 32;
        let bits = shift % 32;
        if words >= a.len() {
            return Vec::new();
        }
        let mut out = a[words..].to_vec();
        if bits != 0 {
            let mut carry = 0u32;
            for n in out.iter_mut().rev() {
                let old = *n;
                *n = (old >> bits) | carry;
                carry = old << (32 - bits);
            }
        }
        Self::trim(&mut out);
        out
    }

    fn nat_div_small(a: &[u32], divisor: u32) -> (Vec<u32>, u32) {
        let mut out = vec![0u32; a.len()];
        let mut rem = 0u64;
        for i in (0..a.len()).rev() {
            let n = (rem << 32) | a[i] as u64;
            out[i] = (n / divisor as u64) as u32;
            rem = n % divisor as u64;
        }
        Self::trim(&mut out);
        (out, rem as u32)
    }

    fn nat_rem_small(a: &[u32], divisor: u32) -> u32 {
        if divisor.is_power_of_two() {
            return a.first().copied().unwrap_or(0) & (divisor - 1);
        }
        let divisor = divisor as u64;
        let reciprocal = u64::MAX / divisor;
        let mut rem = 0u64;
        for &word in a.iter().rev() {
            let value = (rem << 32) | word as u64;
            let quotient = ((value as u128 * reciprocal as u128) >> 64) as u64;
            rem = value - quotient * divisor;
            if rem >= divisor { rem -= divisor; }
        }
        rem as u32
    }

    #[inline(always)]
    fn nat_div_small_inplace(a: &mut Vec<u32>, divisor: u32) -> u32 {
        let mut rem = 0u64;
        for word in a.iter_mut().rev() {
            let value = (rem << 32) | *word as u64;
            *word = (value / divisor as u64) as u32;
            rem = value % divisor as u64;
        }
        Self::trim(a);
        rem as u32
    }

    fn nat_decimal_chunks(digits: &[u32], powers: &[Vec<u32>], output: &mut Vec<u32>) {
        if digits.len() <= 32 || powers.is_empty() {
            let mut remaining = digits.to_vec();
            while !remaining.is_empty() {
                output.push(Self::nat_div_small_inplace(&mut remaining, 1_000_000_000));
            }
            return;
        }
        let half = Self::nat_bits(digits) / 2;
        let mut index = 0;
        while index + 1 < powers.len() && Self::nat_bits(&powers[index + 1]) <= half { index += 1; }
        let (q, r) = Self::nat_divmod(digits, &powers[index]);
        let start = output.len();
        Self::nat_decimal_chunks(&r, &powers[..index], output);
        output.resize(start + (1usize << index), 0);
        Self::nat_decimal_chunks(&q, &powers[..=index], output);
    }

    // Combine base-`base` chunks (most significant first) by divide and conquer:
    // left * base^len(right) + right with cached base^(2^k) powers, so decimal
    // parsing is subquadratic like CPython's large-int conversion.
    // base^(2^k) ladders shared by every parse and print of this process.
    fn with_power_ladder<R>(base: u32, body: impl FnOnce(&mut Vec<Vec<u32>>) -> R) -> R {
        thread_local! {
            static LADDERS: std::cell::RefCell<Vec<(u32, Vec<Vec<u32>>)>> = std::cell::RefCell::new(Vec::new());
        }
        let mut ladder = LADDERS.with(|ladders| {
            let mut ladders = ladders.borrow_mut();
            ladders.iter_mut().find(|entry| entry.0 == base).map(|entry| std::mem::take(&mut entry.1)).unwrap_or_default()
        });
        let result = body(&mut ladder);
        LADDERS.with(|ladders| {
            let mut ladders = ladders.borrow_mut();
            match ladders.iter_mut().find(|entry| entry.0 == base) {
                Some(entry) => entry.1 = ladder,
                None => ladders.push((base, ladder)),
            }
        });
        result
    }
    fn nat_from_chunks(chunks: &[u32], base: u32) -> Vec<u32> {
        fn build(chunks: &[u32], powers: &mut Vec<Vec<u32>>, base: u32) -> Vec<u32> {
            if chunks.len() <= 32 {
                let mut digits = Vec::<u32>::new();
                for &chunk in chunks {
                    let mut carry = chunk as u64;
                    for word in digits.iter_mut() {
                        let result = *word as u64 * base as u64 + carry;
                        *word = result as u32;
                        carry = result >> 32;
                    }
                    if carry != 0 { digits.push(carry as u32); }
                }
                return digits;
            }
            let mut level = 0usize;
            while (2usize << level) < chunks.len() { level += 1; }
            while powers.len() <= level {
                let next = match powers.last() {
                    None => vec![base],
                    Some(previous) => Int::nat_mul(previous, previous),
                };
                powers.push(next);
            }
            let right = 1usize << level;
            let (high, low) = chunks.split_at(chunks.len() - right);
            let high = build(high, powers, base);
            let low = build(low, powers, base);
            let mut result = Int::nat_mul(&high, &powers[level]);
            if result.len() < low.len() { result.resize(low.len(), 0); }
            let result = Int::nat_add(&result, &low);
            let mut result = result;
            Int::trim(&mut result);
            result
        }
        Int::with_power_ladder(base, |powers| build(chunks, powers, base))
    }

    fn accumulate_digits(digits: &mut Vec<u32>, small: &mut u128, base: u32, value: u32) {
        if INT_BITS != 0 {
            *small = small.wrapping_mul(base as u128).wrapping_add(value as u128);
            return;
        }
        if digits.is_empty() {
            if let Some(result) = small.checked_mul(base as u128).and_then(|x| x.checked_add(value as u128)) {
                *small = result;
                return;
            }
            let mut magnitude = *small;
            while magnitude != 0 {
                digits.push(magnitude as u32);
                magnitude >>= 32;
            }
        }
        let mut carry = value as u64;
        for word in digits.iter_mut() {
            let result = *word as u64 * base as u64 + carry;
            *word = result as u32;
            carry = result >> 32;
        }
        if carry != 0 { digits.push(carry as u32); }
    }

    // Knuth's normalized long division, with base 2^32 and 64-bit trial quotients.
    fn nat_divmod(a: &[u32], b: &[u32]) -> (Vec<u32>, Vec<u32>) {
        Self::nat_divrem(a, b, true)
    }

    fn nat_divrem(a: &[u32], b: &[u32], want_quotient: bool) -> (Vec<u32>, Vec<u32>) {
        if Self::nat_has_short_quotient(a, b) {
            return Self::nat_divrem_prefix(a, b, want_quotient);
        }
        if b.len() >= 256 && a.len().saturating_sub(b.len()) >= 128 {
            return Self::nat_divrem_recursive(a, b, want_quotient);
        }
        Self::nat_divrem_long(a, b, want_quotient)
    }

    fn nat_has_short_quotient(a: &[u32], b: &[u32]) -> bool {
        let extra = a.len().saturating_sub(b.len());
        b.len() >= 2048 && extra >= 128 && extra <= b.len() / 2 - 2
    }

    fn nat_divrem_prefix(a: &[u32], b: &[u32], want_quotient: bool) -> (Vec<u32>, Vec<u32>) {
        debug_assert!(Self::nat_has_short_quotient(a, b));
        let kept = a.len() - b.len() + 2;
        let cut = b.len() - kept;
        let mut quotient = Self::nat_divrem(&a[cut..], &b[cut..], true).0;
        let mut product = Self::nat_mul(b, &quotient);
        // The two guard limbs make the prefix quotient at most one too high,
        // including when the divisor's highest word is not normalized.
        if Self::nat_cmp(&product, a) == std::cmp::Ordering::Greater {
            if want_quotient { quotient = Self::nat_sub(&quotient, &[1]); }
            product = Self::nat_sub(&product, b);
        }
        let remainder = Self::nat_sub(a, &product);
        debug_assert!(Self::nat_cmp(&remainder, b) == std::cmp::Ordering::Less);
        (if want_quotient { quotient } else { Vec::new() }, remainder)
    }

    fn nat_divrem_cached(a: &[u32], b: &[u32], want_quotient: bool, cache: Option<&IntDivisionCache>) -> (Vec<u32>, Vec<u32>) {
        if b.len() >= 256 && a.len() / b.len() < 3 {
            return Self::nat_divrem(a, b, want_quotient);
        }
        if b.len() >= 256 && a.len().saturating_sub(b.len()) >= 128 {
            if let Some(cache) = cache {
                if cache.get().is_none() {
                    let _ = cache.set(Box::new(std::cell::OnceCell::new()));
                    return Self::nat_divrem(a, b, want_quotient);
                }
                let shift = b.last().unwrap().leading_zeros() as usize;
                let divisor = if shift == 0 { std::borrow::Cow::Borrowed(b) }
                    else { std::borrow::Cow::Owned(Self::nat_shl(b, shift)) };
                let dividend = if shift == 0 { std::borrow::Cow::Borrowed(a) }
                    else { std::borrow::Cow::Owned(Self::nat_shl(a, shift)) };
                let state = cache.get_or_init(|| Box::new(std::cell::OnceCell::new()));
                let inverse = state.get_or_init(|| Self::nat_reciprocal(&divisor));
                let (q, r) = Self::nat_divrem_inverse(&dividend, &divisor, inverse, want_quotient);
                return (q, if shift == 0 { r } else { Self::nat_shr(&r, shift) });
            }
        }
        Self::nat_divrem(a, b, want_quotient)
    }

    fn nat_trimmed(mut words: &[u32]) -> &[u32] {
        while words.last() == Some(&0) { words = &words[..words.len() - 1]; }
        words
    }

    fn nat_divrem_recursive(a: &[u32], b: &[u32], want_quotient: bool) -> (Vec<u32>, Vec<u32>) {
        if Self::nat_cmp(a, b) == std::cmp::Ordering::Less {
            return (Vec::new(), a.to_vec());
        }
        // Round the divisor length to the recursive split unit. Both operands
        // receive the same low zero words, so the quotient is unchanged.
        let mut unit = 1usize;
        while b.len() / unit + usize::from(b.len() % unit != 0) > 64 {
            unit = unit.checked_mul(2).expect("integer limb count overflow");
        }
        let padding = (unit - b.len() % unit) % unit;
        let n = b.len().checked_add(padding).expect("integer limb count overflow");
        let shift = b.last().unwrap().leading_zeros() as usize;
        let mut divisor = vec![0; padding];
        divisor.extend(Self::nat_shl(b, shift));
        let mut dividend = vec![0; padding];
        dividend.extend(Self::nat_shl(a, shift));
        let mut quotient = if want_quotient { vec![0; a.len() - b.len() + 1] } else { Vec::new() };
        let mut remainder = Vec::new();
        let blocks = dividend.len() / n + usize::from(dividend.len() % n != 0);
        for block in (0..blocks).rev() {
            let start = block * n;
            let end = dividend.len().min(start.saturating_add(n));
            let mut current = Vec::with_capacity((end - start).checked_add(remainder.len()).expect("integer limb count overflow"));
            current.extend_from_slice(&dividend[start..end]);
            current.extend_from_slice(&remainder);
            Self::trim(&mut current);
            let (q, r) = Self::nat_divrem_2by1(&current, &divisor);
            if want_quotient && !q.is_empty() { quotient[start..start + q.len()].copy_from_slice(&q); }
            remainder = r;
        }
        Self::trim(&mut quotient);
        debug_assert!(remainder.iter().take(padding).all(|&word| word == 0));
        let remainder = if remainder.len() <= padding { Vec::new() }
            else { Self::nat_shr(&remainder[padding..], shift) };
        (quotient, remainder)
    }

    fn nat_divrem_2by1(a: &[u32], b: &[u32]) -> (Vec<u32>, Vec<u32>) {
        let n = b.len();
        debug_assert!(n > 0 && b[n - 1] & 0x8000_0000 != 0);
        debug_assert!(a.len() <= n * 2);
        if Self::nat_cmp(a, b) == std::cmp::Ordering::Less {
            return (Vec::new(), a.to_vec());
        }
        if n <= 64 || n % 2 != 0 { return Self::nat_divrem_long(a, b, true); }
        let half = n / 2;
        let (high_q, high_r) = Self::nat_divrem_3by2(&a[half..], b);
        let mut low_a = a[..half].to_vec();
        low_a.extend_from_slice(&high_r);
        Self::trim(&mut low_a);
        let (mut q, r) = Self::nat_divrem_3by2(&low_a, b);
        debug_assert!(q.len() <= half && high_q.len() <= half);
        if !high_q.is_empty() { q.resize(half, 0); q.extend_from_slice(&high_q); }
        (q, r)
    }

    fn nat_divrem_3by2(a: &[u32], b: &[u32]) -> (Vec<u32>, Vec<u32>) {
        let half = b.len() / 2;
        debug_assert!(b.len() == half * 2 && a.len() <= half * 3);
        if Self::nat_cmp(a, b) == std::cmp::Ordering::Less {
            return (Vec::new(), a.to_vec());
        }
        let upper_b = &b[half..];
        let upper_a = if a.len() > half * 2 { &a[half * 2..] } else { &[] };
        let (mut q, r) = if Self::nat_cmp(upper_a, upper_b) == std::cmp::Ordering::Less {
            Self::nat_divrem_2by1(&a[half..], upper_b)
        } else {
            debug_assert_eq!(upper_a, upper_b);
            (vec![u32::MAX; half], Self::nat_add(Self::nat_trimmed(&a[half..half * 2]), upper_b))
        };
        let mut residual = a[..half].to_vec();
        residual.extend_from_slice(&r);
        Self::trim(&mut residual);
        let product = Self::nat_mul(&q, &b[..half]);
        let mut corrections = 0;
        // The normalized upper-half estimate is never low and is at most
        // two too high. Correct the signed residual without signed limbs.
        while Self::nat_cmp(&residual, &product) == std::cmp::Ordering::Less {
            q = Self::nat_sub(&q, &[1]);
            residual = Self::nat_add(&residual, b);
            corrections += 1;
        }
        debug_assert!(corrections <= 2);
        let remainder = Self::nat_sub(&residual, &product);
        debug_assert!(Self::nat_cmp(&remainder, b) == std::cmp::Ordering::Less);
        (q, remainder)
    }

    fn nat_reciprocal(divisor: &[u32]) -> Vec<u32> {
        let n = divisor.len();
        debug_assert!(divisor.last().unwrap() & 0x8000_0000 != 0);
        let double = n.checked_mul(2).expect("integer limb count overflow");
        let mut scale = vec![0; double.checked_add(1).expect("integer limb count overflow")];
        scale[double] = 1;
        if n <= 32 { return Self::nat_divrem_long(&scale, divisor, true).0; }
        let low = n / 2;
        let upper = Self::nat_reciprocal(&divisor[low..]);
        let mut estimate = vec![0; low];
        estimate.extend_from_slice(&upper);
        let squared = Self::nat_mul(&estimate, &estimate);
        let product = Self::nat_mul(divisor, &squared);
        let mut correction = product[double..].to_vec();
        if product[..double].iter().any(|&word| word != 0) {
            correction = Self::nat_add(&correction, &[1]);
        }
        let mut inverse = Self::nat_sub(&Self::nat_add(&estimate, &estimate), &correction);
        let product = Self::nat_mul(divisor, &inverse);
        let mut remainder = Self::nat_sub(&scale, &product);
        // With a normalized divisor, one precision-doubling step undershoots
        // floor(B^(2n)/divisor) by at most 17, including rounding, for B=2^32.
        while Self::nat_cmp(&remainder, divisor) != std::cmp::Ordering::Less {
            inverse = Self::nat_add(&inverse, &[1]);
            remainder = Self::nat_sub(&remainder, divisor);
        }
        inverse
    }

    fn nat_divrem_inverse(a: &[u32], b: &[u32], inverse: &[u32], want_quotient: bool) -> (Vec<u32>, Vec<u32>) {
        let n = b.len();
        let mut quotient = if want_quotient { vec![0; a.len() - n + 1] } else { Vec::new() };
        let mut remainder = Vec::new();
        let blocks = a.len() / n + usize::from(a.len() % n != 0);
        for block in (0..blocks).rev() {
            let start = block * n;
            let end = a.len().min(start.saturating_add(n));
            let capacity = (end - start).checked_add(remainder.len()).expect("integer limb count overflow");
            let mut dividend = Vec::with_capacity(capacity);
            dividend.extend_from_slice(&a[start..end]);
            dividend.extend_from_slice(&remainder);
            Self::trim(&mut dividend);
            if Self::nat_cmp(&dividend, b) == std::cmp::Ordering::Less {
                remainder = dividend;
                continue;
            }
            let upper = if dividend.len() > n { &dividend[n..] } else { &[] };
            let mut q = Self::nat_mul(upper, inverse);
            let low_words = n.min(q.len());
            std::mem::drop(q.drain(..low_words));
            Self::trim(&mut q);
            remainder = Self::nat_sub(&dividend, &Self::nat_mul(b, &q));
            // Ignoring the lower n dividend words lowers the estimate by
            // less than two more units; the exact quotient is at most 3 away.
            let mut corrections = 0;
            while Self::nat_cmp(&remainder, b) != std::cmp::Ordering::Less {
                q = Self::nat_add(&q, &[1]);
                remainder = Self::nat_sub(&remainder, b);
                corrections += 1;
            }
            debug_assert!(corrections <= 3);
            debug_assert!(q.len() <= n);
            if want_quotient { quotient[start..start + q.len()].copy_from_slice(&q); }
        }
        Self::trim(&mut quotient);
        (quotient, remainder)
    }

    fn nat_divrem_long(a: &[u32], b: &[u32], want_quotient: bool) -> (Vec<u32>, Vec<u32>) {
        debug_assert!(!b.is_empty());
        if Self::nat_cmp(a, b) == std::cmp::Ordering::Less {
            return (Vec::new(), a.to_vec());
        }
        if b.len() == 1 {
            if !want_quotient {
                let r = Self::nat_rem_small(a, b[0]);
                return (Vec::new(), if r == 0 { Vec::new() } else { vec![r] });
            }
            let (q, r) = Self::nat_div_small(a, b[0]);
            return (q, if r == 0 { Vec::new() } else { vec![r] });
        }
        if b.len() >= 16 && a.len() - b.len() >= 4 {
            return Self::nat_divrem_wide(a, b, want_quotient);
        }
        let shift = b.last().unwrap().leading_zeros() as usize;
        let v = Self::nat_shl(b, shift);
        let mut u = Self::nat_shl(a, shift);
        u.resize(a.len() + 1, 0);
        let n = b.len();
        let m = a.len() - n;
        let divisor = &v[..n];
        let base = 1u64 << 32;
        let mut quotient = if want_quotient { vec![0u32; m + 1] } else { Vec::new() };
        for j in (0..=m).rev() {
            let (window, high) = u[j..j + n + 1].split_at_mut(n);
            let numerator = ((high[0] as u64) << 32) | window[n - 1] as u64;
            let top = divisor[n - 1] as u64;
            let mut qhat = numerator / top;
            if qhat >= base {
                qhat = base - 1;
            }
            let mut rhat = numerator - qhat * top;
            while rhat < base && qhat * divisor[n - 2] as u64 > (rhat << 32) + window[n - 2] as u64 {
                qhat -= 1;
                rhat += top;
            }
            let mut borrow = 0u64;
            for (word, &vword) in window.iter_mut().zip(divisor) {
                let product = qhat * vword as u64 + borrow;
                let low = product as u32 as u64;
                let old = *word as u64;
                *word = old.wrapping_sub(low) as u32;
                borrow = (product >> 32) + u64::from(old < low);
            }
            let negative = (high[0] as u64) < borrow;
            high[0] = (high[0] as u64).wrapping_sub(borrow) as u32;
            if negative {
                qhat -= 1;
                let mut carry = 0u64;
                for (word, &vword) in window.iter_mut().zip(divisor) {
                    let total = *word as u64 + vword as u64 + carry;
                    *word = total as u32;
                    carry = total >> 32;
                }
                high[0] = (high[0] as u64 + carry) as u32;
            }
            if want_quotient { quotient[j] = qhat as u32; }
        }
        Self::trim(&mut quotient);
        let remainder = Self::nat_shr(&u[..n], shift);
        (quotient, remainder)
    }

    fn nat_divrem_wide(a: &[u32], b: &[u32], want_quotient: bool) -> (Vec<u32>, Vec<u32>) {
        let pack = |words: &[u32]| -> Vec<u64> {
            words.chunks(2).map(|pair| pair[0] as u64 | ((pair.get(1).copied().unwrap_or(0) as u64) << 32)).collect()
        };
        let unpack = |words: &[u64]| -> Vec<u32> {
            let mut out = Vec::with_capacity(words.len().checked_mul(2).expect("integer limb count overflow"));
            for &word in words { out.push(word as u32); out.push((word >> 32) as u32); }
            Self::trim(&mut out);
            out
        };
        let mut v = pack(b);
        let mut u = pack(a);
        let (n, m) = (v.len(), u.len() - v.len());
        let shift = v[n - 1].leading_zeros();
        let mut carry = 0;
        if shift != 0 {
            for word in &mut v {
                let old = *word;
                *word = (old << shift) | carry;
                carry = old >> (64 - shift);
            }
            debug_assert_eq!(carry, 0);
            for word in &mut u {
                let old = *word;
                *word = (old << shift) | carry;
                carry = old >> (64 - shift);
            }
        }
        u.push(carry);
        let base = 1u128 << 64;
        let mut quotient = if want_quotient { vec![0; m + 1] } else { Vec::new() };
        for j in (0..=m).rev() {
            let (window, high) = u[j..j + n + 1].split_at_mut(n);
            let numerator = ((high[0] as u128) << 64) | window[n - 1] as u128;
            let top = v[n - 1] as u128;
            let mut qhat = if high[0] == v[n - 1] { base - 1 } else { numerator / top };
            let mut rhat = numerator - qhat * top;
            while rhat < base && qhat * v[n - 2] as u128 > (rhat << 64) + window[n - 2] as u128 {
                qhat -= 1;
                rhat += top;
            }
            let mut borrow = 0u128;
            for (word, &vword) in window.iter_mut().zip(&v) {
                let product = qhat * vword as u128 + borrow;
                let low = product as u64;
                let old = *word;
                *word = old.wrapping_sub(low);
                borrow = (product >> 64) + u128::from(old < low);
            }
            let negative = (high[0] as u128) < borrow;
            high[0] = high[0].wrapping_sub(borrow as u64);
            if negative {
                qhat -= 1;
                let mut carry = 0u128;
                for (word, &vword) in window.iter_mut().zip(&v) {
                    let total = *word as u128 + vword as u128 + carry;
                    *word = total as u64;
                    carry = total >> 64;
                }
                high[0] = high[0].wrapping_add(carry as u64);
            }
            if want_quotient { quotient[j] = qhat as u64; }
        }
        if shift != 0 {
            for i in 0..n {
                u[i] = (u[i] >> shift) | if i + 1 < n { u[i + 1] << (64 - shift) } else { 0 };
            }
        }
        (unpack(&quotient), unpack(&u[..n]))
    }

    fn exact_big_word_add(negative:bool,digits:&[u32],value:i128)->Option<Self>{
        let magnitude=value.unsigned_abs();
        if magnitude>u32::MAX as u128{return None;}
        let mut output=digits.to_vec();
        let mut pending=magnitude as u64;
        if negative==(value<0){
            for digit in &mut output{
                if pending==0{break;}
                let total=*digit as u64+pending;
                *digit=total as u32;pending=total>>32;
            }
            if pending!=0{output.push(pending as u32);}
        }else{
            for digit in &mut output{
                if pending==0{break;}
                let previous=*digit as u64;
                *digit=previous.wrapping_sub(pending)as u32;
                pending=u64::from(previous<pending);
            }
            debug_assert_eq!(pending,0);
        }
        Some(Self::exact_parts(negative,output))
    }
    fn exact_big_word_mul(negative:bool,digits:&[u32],value:i128)->Option<Self>{
        let magnitude=value.unsigned_abs();
        if magnitude>u32::MAX as u128{return None;}
        if magnitude==0{return Some(Self::exact_small(0));}
        let capacity=digits.len().checked_add(1).expect("big integer length overflow");
        let mut output=Vec::with_capacity(capacity);
        let mut carry=0_u64;
        for digit in digits{
            let total=(*digit as u64)*(magnitude as u64)+carry;
            output.push(total as u32);carry=total>>32;
        }
        if carry!=0{output.push(carry as u32);}
        Some(Self::exact_parts(negative^(value<0),output))
    }
    fn exact_add(&self, other: &Self) -> Self {
        if self.is_zero() { return other.clone(); }
        if other.is_zero() { return self.clone(); }
        if let (IntRepr::Big { negative: a, digits: x }, IntRepr::Big { negative: b, digits: y }) = (&self.0, &other.0) {
            if a != b && std::rc::Rc::ptr_eq(x, y) { return Self::exact_small(0); }
        }
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            if let Some(n) = a.checked_add(*b) {
                return Self::exact_small(n);
            }
        }
        match (&self.0,&other.0){
            (IntRepr::Big{negative,digits},IntRepr::Small(value))|
            (IntRepr::Small(value),IntRepr::Big{negative,digits})=>{
                if let Some(result)=Self::exact_big_word_add(*negative,digits,*value){return result;}
            },
            _=>{},
        }
        let a = self.magnitude();
        let b = other.magnitude();
        if self.is_negative() == other.is_negative() {
            Self::exact_parts(self.is_negative(), Self::nat_add(&a, &b))
        } else {
            match Self::nat_cmp(&a, &b) {
                std::cmp::Ordering::Less => {
                    Self::exact_parts(other.is_negative(), Self::nat_sub(&b, &a))
                }
                _ => Self::exact_parts(self.is_negative(), Self::nat_sub(&a, &b)),
            }
        }
    }
    fn exact_neg(&self) -> Self {
        if let IntRepr::Big { negative, digits } = &self.0 {
            return Self::shared_parts(!negative, digits.clone());
        }
        if let IntRepr::Small(n) = self.0 {
            if let Some(x) = n.checked_neg() {
                return Self::exact_small(x);
            }
        }
        Self::exact_parts(!self.is_negative(), self.magnitude().into_owned())
    }
    fn exact_mul(&self, other: &Self) -> Self {
        if self.is_zero() || other.is_zero() { return Self::exact_small(0); }
        match (&self.0, &other.0) {
            (IntRepr::Small(1), _) => return other.clone(),
            (_, IntRepr::Small(1)) => return self.clone(),
            (IntRepr::Small(-1), _) => return other.exact_neg(),
            (_, IntRepr::Small(-1)) => return self.exact_neg(),
            _ => {},
        }
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            if let Some(n) = a.checked_mul(*b) {
                return Self::exact_small(n);
            }
        }
        match (&self.0,&other.0){
            (IntRepr::Big{negative,digits},IntRepr::Small(value))|
            (IntRepr::Small(value),IntRepr::Big{negative,digits})=>{
                if let Some(result)=Self::exact_big_word_mul(*negative,digits,*value){return result;}
            },
            _=>{},
        }
        Self::exact_parts(
            self.is_negative() ^ other.is_negative(),
            Self::nat_mul(&self.magnitude(), &other.magnitude()),
        )
    }
    #[inline(always)]
    fn add(&self, other: &Self) -> Self {
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            if INT_BITS != 0 {
                return Self::from_i128(a.wrapping_add(*b));
            }
            if let Some(value) = a.checked_add(*b) {
                return Self::exact_small(value);
            }
        }
        self.exact_add(other).normalized()
    }
    #[inline(always)]
    fn sub(&self, other: &Self) -> Self {
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            if INT_BITS != 0 {
                return Self::from_i128(a.wrapping_sub(*b));
            }
            if let Some(value) = a.checked_sub(*b) {
                return Self::exact_small(value);
            }
        }
        self.sub_extended(other)
    }
    #[inline(never)]
    fn sub_extended(&self, other: &Self) -> Self {
        self.exact_add(&other.exact_neg()).normalized()
    }
    #[inline(always)]
    fn mul(&self, other: &Self) -> Self {
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            if INT_BITS != 0 {
                return Self::from_i128(a.wrapping_mul(*b));
            }
            if *a == *a as i64 as i128 && *b == *b as i64 as i128 {
                return Self::exact_small((*a as i64 as i128) * (*b as i64 as i128));
            }
            if let Some(value) = a.checked_mul(*b) {
                return Self::exact_small(value);
            }
        }
        self.exact_mul(other).normalized()
    }
    #[inline(always)]
    fn neg(&self) -> Self {
        if let IntRepr::Small(n) = self.0 {
            if INT_BITS != 0 {
                return Self::from_i128(n.wrapping_neg());
            }
            if let Some(value) = n.checked_neg() {
                return Self::exact_small(value);
            }
        }
        self.exact_neg().normalized()
    }
    fn abs(&self) -> Self {
        if self.is_negative() {
            self.neg()
        } else {
            self.clone()
        }
    }

    fn exact_divmod(&self, other: &Self) -> Result<(Self, Self), String> {
        if other.is_zero() {
            return Err("ZeroDivisionError: division by zero".into());
        }
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            if let Some(mut q) = a.checked_div(*b) {
                let mut r = a % b;
                if r != 0 && (r < 0) != (*b < 0) {
                    q -= 1;
                    r += b;
                }
                return Ok((Self::exact_small(q), Self::exact_small(r)));
            }
        }
        let a = self.magnitude();
        let b = other.magnitude();
        let cache = match &other.0 { IntRepr::Big { digits, .. } => Some(&digits.division), _ => None };
        let (mut q, mut r) = Self::nat_divrem_cached(&a, &b, true, cache);
        let different = self.is_negative() ^ other.is_negative();
        if different && !r.is_empty() {
            q = Self::nat_add(&q, &[1]);
            r = Self::nat_sub(&b, &r);
        }
        Ok((
            Self::exact_parts(different, q),
            Self::exact_parts(other.is_negative(), r),
        ))
    }
    fn divmod(&self, other: &Self) -> Result<(Self, Self), String> {
        self.exact_divmod(other)
            .map(|(q, r)| (q.normalized(), r.normalized()))
    }

    #[inline(always)]
    fn exact_remainder(&self, other: &Self) -> Result<Self, String> {
        if let IntRepr::Small(divisor) = other.0 {
            let magnitude = divisor.unsigned_abs();
            if magnitude == 0 { return Err("ZeroDivisionError: division by zero".into()); }
            if magnitude <= u32::MAX as u128 {
                return Ok(Self::exact_small(self.remainder_word(divisor)));
            }
        }
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            if *b == 0 { return Err("ZeroDivisionError: division by zero".into()); }
            if *b == -1 { return Ok(Self::exact_small(0)); }
            let mut r = if *a == *a as i64 as i128 && *b == *b as i64 as i128 {
                (*a as i64 % *b as i64) as i128
            } else { a % b };
            if r != 0 && (r < 0) != (*b < 0) { r += b; }
            return Ok(Self::exact_small(r));
        }
        self.remainder_extended(other)
    }

    #[inline(always)]
    fn remainder_word(&self, divisor: i128) -> i128 {
        let magnitude = divisor.unsigned_abs() as u32;
        let mut result = match &self.0 {
            IntRepr::Small(value) => {
                if *value == *value as i64 as i128 {
                    (value.unsigned_abs() as u64 % magnitude as u64) as i128
                } else { (value.unsigned_abs() % magnitude as u128) as i128 }
            },
            IntRepr::Big { digits, .. } => Self::nat_rem_small(digits, magnitude) as i128,
        };
        if result != 0 && self.is_negative() != (divisor < 0) { result = magnitude as i128 - result; }
        if divisor < 0 { result = -result; }
        result
    }

    #[inline(never)]
    fn remainder_extended(&self, other: &Self) -> Result<Self, String> {
        if other.is_zero() { return Err("ZeroDivisionError: division by zero".into()); }
        let a = self.magnitude();
        let b = other.magnitude();
        let cache = match &other.0 { IntRepr::Big { digits, .. } => Some(&digits.division), _ => None };
        let (_, mut r) = Self::nat_divrem_cached(&a, &b, false, cache);
        if self.is_negative() != other.is_negative() && !r.is_empty() {
            r = Self::nat_sub(&b, &r);
        }
        Ok(Self::exact_parts(other.is_negative(), r))
    }

    #[inline(always)]
    fn modulo(&self, other: &Self) -> Result<Self, String> {
        self.exact_remainder(other).map(Self::normalized)
    }

    fn twos(&self, words: usize) -> Vec<u32> {
        let mut out = self.magnitude().into_owned();
        out.resize(words, 0);
        if self.is_negative() {
            let mut carry = 1u64;
            for n in &mut out {
                let total = (!*n) as u64 + carry;
                *n = total as u32;
                carry = total >> 32;
            }
        }
        out
    }
    #[inline(always)]
    fn bitop(&self, other: &Self, op: u8) -> Self {
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            return Self::from_i128(match op {
                0 => a & b,
                1 => a | b,
                _ => a ^ b,
            });
        }
        self.bitop_extended(other, op)
    }

    #[inline(never)]
    fn bitop_extended(&self, other: &Self, op: u8) -> Self {
        if let (IntRepr::Big { negative: a, digits: x }, IntRepr::Big { negative: b, digits: y }) = (&self.0, &other.0) {
            if a == b && std::rc::Rc::ptr_eq(x, y) {
                return if op == 2 { Self::from_i128(0) } else { self.clone().normalized() };
            }
        }
        if op == 0 {
            let masked = match (&self.0, &other.0) {
                (IntRepr::Big { negative, digits }, IntRepr::Small(mask)) if *mask >= 0 => Some((*negative, digits, *mask as u128)),
                (IntRepr::Small(mask), IntRepr::Big { negative, digits }) if *mask >= 0 => Some((*negative, digits, *mask as u128)),
                _ => None,
            };
            if let Some((negative, digits, mask)) = masked {
                let mut value = 0u128;
                for (i, &word) in digits.iter().take(4).enumerate() {
                    value |= (word as u128) << (32 * i);
                }
                if negative { value = value.wrapping_neg(); }
                return Self::from_i128((value & mask) as i128);
            }
        }
        if !self.is_negative() && !other.is_negative() {
            let a = self.magnitude();
            let b = other.magnitude();
            let length = if op == 0 { a.len().min(b.len()) } else { a.len().max(b.len()) };
            let mut out = Vec::with_capacity(length);
            match op {
                0 => out.extend(a.iter().zip(b.iter()).map(|(&x, &y)| x & y)),
                1 => out.extend(a.iter().zip(b.iter()).map(|(&x, &y)| x | y)),
                _ => out.extend(a.iter().zip(b.iter()).map(|(&x, &y)| x ^ y)),
            }
            if op != 0 {
                let common = a.len().min(b.len());
                if a.len() > common { out.extend_from_slice(&a[common..]); }
                else { out.extend_from_slice(&b[common..]); }
            }
            return Self::parts(false, out);
        }
        let words = self.bit_length().max(other.bit_length()) / 32 + 1;
        let mut a = self.twos(words);
        let b = other.twos(words);
        for (x, y) in a.iter_mut().zip(b) {
            *x = match op {
                0 => *x & y,
                1 => *x | y,
                _ => *x ^ y,
            };
        }
        let negative = a.last().unwrap() & 0x8000_0000 != 0;
        if negative {
            let mut carry = 1u64;
            for x in &mut a {
                let n = (!*x) as u64 + carry;
                *x = n as u32;
                carry = n >> 32;
            }
        }
        Self::parts(negative, a)
    }
    fn bitand(&self, other: &Self) -> Self {
        self.bitop(other, 0)
    }
    // Truth of `self & other` without building the result.
    #[inline(always)]
    fn bitand_truth(&self, other: &Self) -> bool {
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            return a & b != 0;
        }
        self.bitand_truth_extended(other)
    }
    // `(self & other).bit_count()` without building the conjunction.
    fn bitand_count(&self, other: &Self) -> usize {
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            return (a & b).unsigned_abs().count_ones() as usize;
        }
        if INT_BITS == 0 && !self.is_negative() && !other.is_negative() {
            let a = self.magnitude();
            let b = other.magnitude();
            let n = a.len().min(b.len());
            let mut total = 0usize;
            let mut i = 0;
            while i + 1 < n {
                total += (((a[i] & b[i]) as u64) | (((a[i + 1] & b[i + 1]) as u64) << 32)).count_ones() as usize;
                i += 2;
            }
            if i < n { total += (a[i] & b[i]).count_ones() as usize; }
            return total;
        }
        self.bitand(other).bit_count()
    }
    #[inline(never)]
    fn bitand_truth_extended(&self, other: &Self) -> bool {
        if INT_BITS == 0 && !self.is_negative() && !other.is_negative() {
            let a = self.magnitude();
            let b = other.magnitude();
            return a.iter().zip(b.iter()).any(|(&x, &y)| x & y != 0);
        }
        !self.bitand(other).is_zero()
    }
    fn bitor(&self, other: &Self) -> Self {
        self.bitop(other, 1)
    }
    fn bitxor(&self, other: &Self) -> Self {
        self.bitop(other, 2)
    }
    fn bitop_assign(&mut self, other: &Self, op: u8) {
        if let (IntRepr::Big { negative: a, digits: x }, IntRepr::Big { negative: b, digits: y }) = (&self.0, &other.0) {
            if a == b && std::rc::Rc::ptr_eq(x, y) {
                if op == 2 { *self = Self::from_i128(0); }
                return;
            }
        }
        if op == 0 && matches!(other.0, IntRepr::Small(value) if value >= 0) {
            *self = self.bitand(other);
            return;
        }
        if !self.is_negative() && !other.is_negative()
            && matches!(self.0, IntRepr::Big { .. })
        {
            let IntRepr::Big { mut digits, .. } = std::mem::replace(&mut self.0, IntRepr::Small(0)) else { unreachable!() };
            let right = other.magnitude();
            let output = std::rc::Rc::make_mut(&mut digits);
            if op == 0 { output.truncate(right.len()); }
            match op {
                0 => output.iter_mut().zip(right.iter()).for_each(|(x, &y)| *x &= y),
                1 => output.iter_mut().zip(right.iter()).for_each(|(x, &y)| *x |= y),
                _ => output.iter_mut().zip(right.iter()).for_each(|(x, &y)| *x ^= y),
            }
            if op != 0 && right.len() > output.len() {
                let common = output.len();
                output.extend_from_slice(&right[common..]);
            }
            Self::trim(output);
            *self = Self::shared_parts(false, digits).normalized();
        } else {
            *self = self.bitop(other, op);
        }
    }
    fn invert(&self) -> Self {
        if let IntRepr::Small(n) = self.0 {
            return Self::from_i128(!n);
        }
        self.exact_neg()
            .exact_add(&Self::exact_small(-1))
            .normalized()
    }
    #[inline(always)]
    fn bit_in_limb(&self, limb: usize, mask: u32) -> bool {
        match &self.0 {
            IntRepr::Small(value) if limb < 4 => ((*value >> (limb * 32)) as u32) & mask != 0,
            IntRepr::Small(value) => *value < 0,
            IntRepr::Big { negative, digits } => {
                let Some(&word) = digits.get(limb) else { return *negative; };
                let word = if *negative {
                    let borrow = digits[..limb].iter().all(|digit| *digit == 0);
                    !word.wrapping_sub(u32::from(borrow))
                } else {
                    word
                };
                word & mask != 0
            }
        }
    }
    #[inline]
    fn or_shifted_bit(&mut self, bit: bool, position: &Self) -> Result<(), String> {
        if position.is_negative() {
            return Err("ValueError: negative shift count".into());
        }
        if !bit { return Ok(()); }
        let position = position.to_usize()
            .filter(|index| index.checked_add(32).is_some())
            .ok_or_else(|| "OverflowError: too many digits in integer".to_string())?;
        if self.is_negative() {
            let mask = Self::from_i128(1).shl(&Self::from_i128(position as i128))?;
            self.bitop_assign(&mask, 1);
            return Ok(());
        }
        let index = position / 32;
        let mask = 1_u32 << (position % 32);
        if let IntRepr::Small(value) = &mut self.0 {
            if position < 127 {
                *value |= 1_i128 << position;
                return Ok(());
            }
            let value = *value as u128;
            let mut words = Vec::new();
            words.try_reserve_exact(index + 1).map_err(|_| "MemoryError: integer is too large".to_string())?;
            words.extend((0..4).map(|limb| (value >> (limb * 32)) as u32));
            words.resize(index + 1, 0);
            words[index] |= mask;
            *self = Self::exact_parts(false, words);
        } else if let IntRepr::Big { digits, .. } = &mut self.0 {
            if digits.get(index).is_some_and(|word| word & mask != 0) {
                return Ok(());
            }
            let words = std::rc::Rc::make_mut(digits);
            if index >= words.len() {
                let extra = index + 1 - words.len();
                words.try_reserve(extra).map_err(|_| "MemoryError: integer is too large".to_string())?;
                words.resize(index + 1, 0);
            }
            words[index] |= mask;
        }
        Ok(())
    }
    fn shr_mask(&self, shift: &Self, mask: u128) -> Result<Self, String> {
        if shift.is_negative() {
            return Err("ValueError: negative shift count".into());
        }
        if let IntRepr::Big { negative: false, digits } = &self.0 {
            let Some(bits) = shift.to_usize() else { return Ok(Self::from_i128(0)); };
            let start = bits / 32;
            if start >= digits.len() { return Ok(Self::from_i128(0)); }
            let within = bits % 32;
            if mask == 1 {
                return Ok(Self::from_i128(((digits[start] >> within) & 1) as i128));
            }
            let mut low = 0u128;
            for limb in 0..4 {
                let index = start + limb;
                let a = digits.get(index).copied().unwrap_or(0) as u64;
                let b = digits.get(index + 1).copied().unwrap_or(0) as u64;
                let word = if within == 0 { a as u32 } else { ((a >> within) | (b << (32 - within))) as u32 };
                low |= (word as u128) << (32 * limb);
            }
            return Ok(Self::from_i128((low & mask) as i128));
        }
        self.shr(shift).map(|value| value.bitand(&Self::from_i128(mask as i128)))
    }
    #[inline(always)]
    fn shl(&self, shift: &Self) -> Result<Self, String> {
        if shift.is_negative() {
            return Err("ValueError: negative shift count".into());
        }
        if self.is_zero() {
            return Ok(Self::from_i128(0));
        }
        if INT_BITS != 0 {
            let n = shift.to_usize();
            if n.is_none() || n.unwrap() >= INT_BITS as usize {
                return Ok(Self::from_i128(0));
            }
            return Ok(Self::from_i128(
                self.to_i128().unwrap().wrapping_shl(n.unwrap() as u32),
            ));
        }
        let n = shift
            .to_usize()
            .ok_or_else(|| "OverflowError: too many digits in integer".to_string())?;
        if n == 0 { return Ok(self.clone()); }
        if let IntRepr::Small(value) = self.0 {
            if n < 128 && value >= (i128::MIN >> n) && value <= (i128::MAX >> n) {
                return Ok(Self::exact_small(value << n));
            }
        }
        self.shl_extended(n)
    }

    #[inline(never)]
    fn shl_extended(&self, n: usize) -> Result<Self, String> {
        let size = self
            .bit_length()
            .checked_add(n)
            .and_then(|x| x.checked_add(31))
            .map(|x| x / 32)
            .ok_or_else(|| "OverflowError: too many digits in integer".to_string())?;
        let mut digits = Vec::<u32>::new();
        digits
            .try_reserve_exact(size)
            .map_err(|_| "MemoryError: integer is too large".to_string())?;
        digits.resize(n / 32, 0);
        let mut carry = 0u64;
        for &limb in self.magnitude().iter() {
            let value = ((limb as u64) << (n % 32)) | carry;
            digits.push(value as u32);
            carry = value >> 32;
        }
        if carry != 0 {
            digits.push(carry as u32);
        }
        Ok(Self::exact_parts(self.is_negative(), digits))
    }
    fn shr(&self, shift: &Self) -> Result<Self, String> {
        if shift.is_negative() {
            return Err("ValueError: negative shift count".into());
        }
        let n = match shift.to_usize() {
            Some(n) if n < self.bit_length() => n,
            _ => return Ok(Self::from_i128(if self.is_negative() { -1 } else { 0 })),
        };
        if let IntRepr::Small(value) = self.0 {
            return Ok(Self::from_i128(value >> n));
        }
        let digits = self.magnitude();
        let mut out = Self::nat_shr(&digits, n);
        if self.is_negative() {
            let words = n / 32;
            let bits = n % 32;
            let discarded = digits[..words].iter().any(|&x| x != 0)
                || (bits != 0 && digits[words] & ((1u32 << bits) - 1) != 0);
            if discarded {
                out = Self::nat_add(&out, &[1]);
            }
        }
        Ok(Self::parts(self.is_negative(), out))
    }

    fn magnitude_bit(&self, index: usize) -> bool {
        match &self.0 {
            IntRepr::Small(value) => value.unsigned_abs() & (1u128 << index) != 0,
            IntRepr::Big { digits, .. } => digits[index / 32] & (1u32 << (index % 32)) != 0,
        }
    }

    fn pow(&self, exponent: &Self) -> Result<Self, String> {
        if exponent.is_negative() {
            return Err("ValueError: negative exponent requires floating point power".into());
        }
        let mut result = Self::from_i128(1);
        let mut base = self.clone();
        let bits = exponent.bit_length();
        for i in 0..bits {
            if exponent.magnitude_bit(i) {
                result = result.mul(&base);
            }
            if i + 1 < bits {
                base = base.mul(&base);
            }
        }
        Ok(result)
    }

    fn modpow_word(&self, exponent: &Self, modulus: i128) -> Result<Self, String> {
        let m = modulus.unsigned_abs() as u64;
        if m == 1 { return Ok(Self::from_i128(0)); }
        let mut base = self.exact_remainder(&Self::exact_small(m as i128))?.to_i128().unwrap() as u64;
        if exponent.is_negative() {
            let (mut old_r, mut r) = (m as i128, base as i128);
            let (mut old_t, mut t) = (0i128, 1i128);
            while r != 0 {
                let q = old_r / r;
                (old_r, r) = (r, old_r % r);
                (old_t, t) = (t, old_t - q * t);
            }
            if old_r != 1 { return Err("ValueError: base is not invertible for the given modulus".into()); }
            base = old_t.rem_euclid(m as i128) as u64;
        }
        let mut result = 1u64;
        let bits = exponent.bit_length();
        for i in 0..bits {
            if exponent.magnitude_bit(i) { result = result * base % m; }
            if i + 1 < bits { base = base * base % m; }
        }
        let value = if modulus < 0 && result != 0 { result as i128 - m as i128 } else { result as i128 };
        Ok(Self::from_i128(value))
    }

    fn modpow(&self, exponent: &Self, modulus: &Self) -> Result<Self, String> {
        if modulus.is_zero() {
            return Err("ValueError: pow() 3rd argument cannot be 0".into());
        }
        if let IntRepr::Small(value) = modulus.0 {
            if value.unsigned_abs() <= u32::MAX as u128 { return self.modpow_word(exponent, value); }
        }
        let m = if modulus.is_negative() {
            modulus.exact_neg()
        } else {
            modulus.clone()
        };
        let mut base = self.exact_remainder(&m)?;
        if exponent.is_negative() {
            let (mut old_r, mut r) = (m.clone(), base);
            let (mut old_t, mut t) = (Self::exact_small(0), Self::exact_small(1));
            while !r.is_zero() {
                let (q, rem) = old_r.exact_divmod(&r)?;
                let next = old_t.exact_add(&q.exact_mul(&t).exact_neg());
                old_r = r;
                r = rem;
                old_t = t;
                t = next;
            }
            if old_r != Self::exact_small(1) {
                return Err("ValueError: base is not invertible for the given modulus".into());
            }
            base = old_t.exact_remainder(&m)?;
        }
        let mut result = Self::exact_small(1).exact_remainder(&m)?;
        let bits = exponent.bit_length();
        for i in 0..bits {
            if exponent.magnitude_bit(i) {
                result = result.exact_mul(&base).exact_remainder(&m)?;
            }
            if i + 1 < bits {
                base = base.exact_mul(&base).exact_remainder(&m)?;
            }
        }
        if modulus.is_negative() && !result.is_zero() {
            result = result.exact_add(&m.exact_neg());
        }
        Ok(result.normalized())
    }

    fn decimal_digit(c: char) -> Option<u32> {
        if let Some(n) = c.to_digit(36) {
            return Some(n);
        }
        // Unicode Nd blocks. Mathematical digit styles are five adjacent blocks.
        const ZEROES: &[u32] = &[
            0x660, 0x6f0, 0x7c0, 0x966, 0x9e6, 0xa66, 0xae6, 0xb66, 0xbe6, 0xc66, 0xce6, 0xd66,
            0xde6, 0xe50, 0xed0, 0xf20, 0x1040, 0x1090, 0x17e0, 0x1810, 0x1946, 0x19d0, 0x1a80,
            0x1a90, 0x1b50, 0x1bb0, 0x1c40, 0x1c50, 0xa620, 0xa8d0, 0xa900, 0xa9d0, 0xa9f0, 0xaa50,
            0xabf0, 0xff10, 0x104a0, 0x10d30, 0x10d40, 0x11066, 0x110f0, 0x11136, 0x111d0, 0x112f0,
            0x11450, 0x114d0, 0x11650, 0x116c0, 0x116d0, 0x116da, 0x11730, 0x118e0, 0x11950,
            0x11bf0, 0x11c50, 0x11d50, 0x11da0, 0x11f50, 0x16130, 0x16a60, 0x16ac0, 0x16b50,
            0x16d70, 0x1ccf0, 0x1d7ce, 0x1d7d8, 0x1d7e2, 0x1d7ec, 0x1d7f6, 0x1e140, 0x1e2f0,
            0x1e4f0, 0x1e5f1, 0x1e950, 0x1fbf0,
        ];
        let x = c as u32;
        ZEROES.iter().find_map(|&zero| {
            if x >= zero && x < zero + 10 {
                Some(x - zero)
            } else {
                None
            }
        })
    }
    fn parse(text: &str, base: u32) -> Result<Self, String> {
        Self::parse_digits(text.trim().chars(), base, Self::decimal_digit)
    }
    fn parse_ascii(text: &[u8], base: u32) -> Result<Self, String> {
        let space = |byte: u8| matches!(byte, 9..=13 | 32);
        let mut first = 0;
        let mut last = text.len();
        while first < last && space(text[first]) { first += 1; }
        while last > first && space(text[last - 1]) { last -= 1; }
        let digits = &text[first..last];
        if base == 2 && !digits.is_empty() {
            if let Some(value) = Self::parse_plain_binary(digits) { return Ok(value); }
        }
        Self::parse_digits(digits.iter().map(|&byte| byte as char), base,
                           |character| character.to_digit(36))
    }
    fn parse_plain_binary(digits: &[u8]) -> Option<Self> {
        if INT_BITS != 0 || digits.len() < 128 {
            let mut value = 0u128;
            for &byte in digits {
                if byte & !1 != b'0' { return None; }
                value = (value << 1) | (byte & 1) as u128;
            }
            return Some(Self::from_i128(value as i128));
        }
        let mut magnitude = Vec::with_capacity(digits.len().div_ceil(32));
        for chunk in digits.rchunks(32) {
            let mut limb = 0u32;
            for &byte in chunk {
                if byte & !1 != b'0' { return None; }
                limb = (limb << 1) | (byte & 1) as u32;
            }
            magnitude.push(limb);
        }
        Some(Self::parts(false, magnitude))
    }
    fn parse_reversed_plain_binary(digits: &[u8]) -> Option<Self> {
        if digits.len() < 128 {
            let mut value = 0u128;
            for (bit, &byte) in digits.iter().enumerate() {
                if byte & !1 != b'0' { return None; }
                value |= ((byte & 1) as u128) << bit;
            }
            return Some(Self::from_i128(value as i128));
        }
        let mut magnitude = Vec::with_capacity(digits.len().div_ceil(32));
        for chunk in digits.chunks(32) {
            let mut limb = 0u32;
            for (bit, &byte) in chunk.iter().enumerate() {
                if byte & !1 != b'0' { return None; }
                limb |= ((byte & 1) as u32) << bit;
            }
            magnitude.push(limb);
        }
        Some(Self::parts(false, magnitude))
    }
    fn parse_digits<I, D>(characters: I, mut base: u32, digit: D) -> Result<Self, String>
    where I: Iterator<Item = char>, D: Fn(char) -> Option<u32> {
        let invalid = || "ValueError: invalid literal for int()".to_string();
        if base != 0 && !(2..=36).contains(&base) {
            return Err("ValueError: int() base must be >= 2 and <= 36, or 0".into());
        }
        let mut characters = characters.peekable();
        let negative = characters.peek() == Some(&'-');
        if matches!(characters.peek().copied(), Some('-' | '+')) {
            characters.next();
        }
        let first = characters.next().ok_or_else(invalid)?;
        let auto = base == 0;
        let mut prefix = false;
        let detected = if digit(first) == Some(0) {
            match characters.peek().copied() {
                Some('x' | 'X') => 16,
                Some('o' | 'O') => 8,
                Some('b' | 'B') => 2,
                _ => 0,
            }
        } else {
            0
        };
        let mut initial = Some(first);
        if detected != 0 && (base == 0 || base == detected) {
            base = detected;
            characters.next();
            initial = None;
            prefix = true;
            if characters.peek() == Some(&'_') {
                characters.next();
            }
        }
        if base == 0 {
            base = 10;
        }
        let packed_bits = if base.is_power_of_two() { base.trailing_zeros() } else { 0 };
        let mut packed_word = 0u64;
        let mut packed_count = 0u32;
        let mut bounded_word = 0u128;
        let mut digits = Vec::<u32>::new();
        let mut chunk_base = 1u32;
        let mut chunk_size = 0u32;
        while chunk_base <= u32::MAX / base {
            chunk_base *= base;
            chunk_size += 1;
        }
        let mut chunk_word = 0u32;
        let mut chunk_count = 0u32;
        // Full chunks of an unbounded result are combined after the scan.
        let mut chunks = Vec::<u32>::new();
        let mut previous_digit = false;
        let mut first_zero = false;
        let mut any_nonzero = false;
        let mut count = 0usize;
        for c in initial.into_iter().chain(characters) {
            if c == '_' {
                if !previous_digit {
                    return Err(invalid());
                }
                previous_digit = false;
                continue;
            }
            let d = digit(c)
                .filter(|&n| n < base)
                .ok_or_else(invalid)?;
            if count == 0 {
                first_zero = d == 0;
            }
            any_nonzero |= d != 0;
            if packed_bits != 0 {
                if INT_BITS != 0 {
                    bounded_word = bounded_word.wrapping_shl(packed_bits) | d as u128;
                } else if any_nonzero {
                    packed_word = (packed_word << packed_bits) | d as u64;
                    packed_count += packed_bits;
                    if packed_count >= 32 {
                        packed_count -= 32;
                        digits.push((packed_word >> packed_count) as u32);
                        packed_word &= (1u64 << packed_count) - 1;
                    }
                }
            } else {
                chunk_word = chunk_word * base + d;
                chunk_count += 1;
                if chunk_count == chunk_size {
                    if INT_BITS != 0 {
                        Self::accumulate_digits(&mut digits, &mut bounded_word, chunk_base, chunk_word);
                    } else {
                        chunks.push(chunk_word);
                    }
                    chunk_word = 0;
                    chunk_count = 0;
                }
            }
            previous_digit = true;
            count += 1;
        }
        if !previous_digit || count == 0 || (auto && !prefix && first_zero && any_nonzero) {
            return Err(invalid());
        }
        if packed_bits == 0 {
            if chunks.len() <= 64 {
                for &chunk in &chunks {
                    Self::accumulate_digits(&mut digits, &mut bounded_word, chunk_base, chunk);
                }
            } else {
                digits = Self::nat_from_chunks(&chunks, chunk_base);
            }
            if chunk_count != 0 {
                let mut factor = 1u32;
                for _ in 0..chunk_count { factor *= base; }
                Self::accumulate_digits(&mut digits, &mut bounded_word, factor, chunk_word);
            }
            if INT_BITS != 0 {
                let value = if negative { bounded_word.wrapping_neg() } else { bounded_word };
                return Ok(Self::from_i128(value as i128));
            }
            if digits.is_empty() {
                if bounded_word <= i128::MAX as u128 || negative && bounded_word == 1u128 << 127 {
                    let value = if negative { bounded_word.wrapping_neg() } else { bounded_word };
                    return Ok(Self::exact_small(value as i128));
                }
                let mut magnitude = bounded_word;
                while magnitude != 0 {
                    digits.push(magnitude as u32);
                    magnitude >>= 32;
                }
            }
        }
        if packed_bits != 0 {
            if INT_BITS != 0 {
                let value = if negative { bounded_word.wrapping_neg() } else { bounded_word };
                return Ok(Self::from_i128(value as i128));
            }
            digits.reverse();
            if packed_count != 0 {
                let mut carry = packed_word as u32;
                for word in &mut digits {
                    let original = *word;
                    *word = (original << packed_count) | carry;
                    carry = original >> (32 - packed_count);
                }
                if carry != 0 { digits.push(carry); }
            }
        }
        Ok(Self::parts(negative, digits))
    }

    fn exact_pow10(mut exponent: usize) -> Self {
        let mut result = Self::exact_small(1);
        let mut base = Self::exact_small(10);
        while exponent != 0 {
            if exponent & 1 != 0 {
                result = result.exact_mul(&base);
            }
            exponent >>= 1;
            if exponent != 0 {
                base = base.exact_mul(&base);
            }
        }
        result
    }

    // Work on exact internal integers: normalizing an intermediate divisor
    // would change rounding near a fixed-width integer's signed boundary.
    fn exact_round_ratio(numerator: &Self, denominator: &Self) -> Self {
        let (quotient, remainder) = numerator.exact_divmod(denominator).unwrap();
        let halfway = remainder.exact_mul(&Self::exact_small(2)).cmp(denominator);
        if halfway == std::cmp::Ordering::Greater
            || (halfway == std::cmp::Ordering::Equal
                && quotient.magnitude().first().is_some_and(|limb| limb & 1 != 0))
        {
            quotient.exact_add(&Self::exact_small(1))
        } else {
            quotient
        }
    }

    fn round_decimal(&self, ndigits: &Self) -> Self {
        if !ndigits.is_negative() || self.is_zero() {
            return self.clone();
        }
        // 10^(bits/3+2) exceeds every value of this bit length. Avoid
        // allocating a decimal power for an arbitrarily large ndigits.
        let bound = self.bit_length() / 3 + 2;
        let exponent = match ndigits.to_i128() {
            Some(n) if n.unsigned_abs() <= bound as u128 => n.unsigned_abs() as usize,
            _ => return Self::from_i128(0),
        };
        let scale = Self::exact_pow10(exponent);
        Self::exact_round_ratio(self, &scale).exact_mul(&scale).normalized()
    }

    fn round_float_decimal(value: f64, ndigits: &Self) -> Result<f64, String> {
        if !value.is_finite() || value == 0.0 {
            return Ok(value);
        }
        // These bounds cover every finite binary64, including subnormals.
        let digits = match ndigits.to_i128() {
            Some(n) if n >= 324 => return Ok(value),
            Some(n) if n <= -309 => return Ok(0.0f64.copysign(value)),
            Some(n) => n as i32,
            None if ndigits.is_negative() => return Ok(0.0f64.copysign(value)),
            None => return Ok(value),
        };
        let bits = value.to_bits();
        let exponent = ((bits >> 52) & 0x7ff) as i32;
        let fraction = bits & ((1u64 << 52) - 1);
        let mantissa = if exponent == 0 { fraction } else { fraction | (1u64 << 52) };
        let power = if exponent == 0 { -1074 } else { exponent - 1023 - 52 };
        let raw = vec![mantissa as u32, (mantissa >> 32) as u32];
        let mut numerator = Self::exact_parts(bits >> 63 != 0, if power >= 0 {
            Self::nat_shl(&raw, power as usize)
        } else {
            raw
        });
        let mut denominator = if power < 0 {
            Self::exact_parts(false, Self::nat_shl(&[1], (-power) as usize))
        } else {
            Self::exact_small(1)
        };
        let scale = Self::exact_pow10(digits.unsigned_abs() as usize);
        if digits >= 0 {
            numerator = numerator.exact_mul(&scale);
        } else {
            denominator = denominator.exact_mul(&scale);
        }
        let rounded = Self::exact_round_ratio(&numerator, &denominator);
        if rounded.is_zero() {
            return Ok(0.0f64.copysign(value));
        }
        if digits >= 0 {
            rounded.ratio(&scale)
        } else {
            rounded.exact_mul(&scale).ratio(&Self::exact_small(1))
                .map_err(|_| "OverflowError: rounded value too large to represent".to_owned())
        }
    }

    fn exact_from_f64(value: f64) -> Result<Self, String> {
        if value.is_nan() {
            return Err("ValueError: cannot convert float NaN to integer".into());
        }
        if value.is_infinite() {
            return Err("OverflowError: cannot convert float infinity to integer".into());
        }
        let bits = value.to_bits();
        let exp = ((bits >> 52) & 0x7ff) as i32;
        let mantissa = bits & ((1u64 << 52) - 1);
        let mantissa = if exp == 0 {
            mantissa
        } else {
            mantissa | (1u64 << 52)
        };
        let power = if exp == 0 { -1074 } else { exp - 1023 - 52 };
        let mut digits = vec![mantissa as u32, (mantissa >> 32) as u32];
        Self::trim(&mut digits);
        let digits = if power >= 0 {
            Self::nat_shl(&digits, power as usize)
        } else {
            Self::nat_shr(&digits, (-power) as usize)
        };
        Ok(Self::exact_parts(bits >> 63 != 0, digits))
    }
    fn from_f64(value: f64) -> Result<Self, String> {
        Self::exact_from_f64(value).map(Self::normalized)
    }
    // Comparisons must not use from_f64: that conversion wraps in fixed-width modes.
    fn cmp_f64(&self, value: f64) -> Option<std::cmp::Ordering> {
        use std::cmp::Ordering;
        if value.is_nan() {
            return None;
        }
        if value == f64::INFINITY {
            return Some(Ordering::Less);
        }
        if value == f64::NEG_INFINITY {
            return Some(Ordering::Greater);
        }
        if value == 0.0 { return Some(self.cmp(&Self::exact_small(0))); }
        let negative = self.is_negative();
        if negative != value.is_sign_negative() {
            return Some(if negative { Ordering::Less } else { Ordering::Greater });
        }
        let bits = value.to_bits();
        let exponent = ((bits >> 52) & 2047) as i32 - 1023;
        let order = if exponent < 0 {
            if self.is_zero() { Ordering::Less } else { Ordering::Greater }
        } else {
            let small = match &self.0 { IntRepr::Small(value) => Some(value.unsigned_abs()), _ => None };
            let digits = match &self.0 { IntRepr::Big { digits, .. } => digits.as_slice(), _ => &[] };
            let integer_bits = small.map_or_else(|| Self::nat_bits(digits), |value| (128 - value.leading_zeros()) as usize);
            let float_bits = exponent as usize + 1;
            let mut order = integer_bits.cmp(&float_bits);
            if order == Ordering::Equal {
                let mantissa = ((bits & ((1_u64 << 52) - 1)) | (1_u64 << 52)) as u128;
                let power = exponent - 52;
                for index in (0..(integer_bits + 31) / 32).rev() {
                    let offset = index * 32;
                    let integer_word = match small {
                        Some(value) => if offset < 128 { (value >> offset) as u32 } else { 0 },
                        None => digits.get(index).copied().unwrap_or(0),
                    };
                    let shift = offset as i32 - power;
                    let float_word = if shift >= 128 || shift <= -32 { 0 }
                        else if shift >= 0 { (mantissa >> shift) as u32 }
                        else { (mantissa << -shift) as u32 };
                    order = integer_word.cmp(&float_word);
                    if order != Ordering::Equal { break; }
                }
                if order == Ordering::Equal && value.fract() != 0.0 { order = Ordering::Less; }
            }
            order
        };
        Some(if negative { order.reverse() } else { order })
    }
    fn to_f64(&self) -> f64 {
        self.ratio(&Self::exact_small(1)).unwrap_or_else(|_| {
            if self.is_negative() {
                f64::NEG_INFINITY
            } else {
                f64::INFINITY
            }
        })
    }
    fn ratio(&self, denominator: &Self) -> Result<f64, String> {
        if denominator.is_zero() {
            return Err("ZeroDivisionError: division by zero".into());
        }
        // Exact doubles divide with one IEEE rounding, CPython's fast path.
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &denominator.0) {
            if a.unsigned_abs() <= 1 << 53 && b.unsigned_abs() <= 1 << 53 {
                return Ok(*a as f64 / *b as f64);
            }
        }
        let sign = u64::from(self.is_negative() ^ denominator.is_negative()) << 63;
        if self.is_zero() {
            return Ok(f64::from_bits(sign));
        }
        let a = self.magnitude();
        let b = denominator.magnitude();
        let mut exponent = Self::nat_bits(&a) as i128 - Self::nat_bits(&b) as i128;
        let overflow =
            || "OverflowError: integer division result too large for a float".to_string();
        if exponent > 1024 {
            return Err(overflow());
        }
        if exponent < -1075 {
            return Ok(f64::from_bits(sign));
        }
        let cmp = if exponent >= 0 {
            Self::nat_cmp(&a, &Self::nat_shl(&b, exponent as usize))
        } else {
            Self::nat_cmp(&Self::nat_shl(&a, (-exponent) as usize), &b)
        };
        if cmp == std::cmp::Ordering::Less {
            exponent -= 1;
        }
        if exponent > 1023 {
            return Err(overflow());
        }
        if exponent < -1075 {
            return Ok(f64::from_bits(sign));
        }
        let subnormal = exponent < -1022;
        let shift = if subnormal { 1074 } else { 52 - exponent };
        let (numerator, divisor) = if shift >= 0 {
            (Self::nat_shl(&a, shift as usize), b.into_owned())
        } else {
            (a.into_owned(), Self::nat_shl(&b, (-shift) as usize))
        };
        let (q, r) = Self::nat_divmod(&numerator, &divisor);
        let mut rounded = 0u64;
        for &limb in q.iter().rev() {
            rounded = (rounded << 32) | limb as u64;
        }
        let rounding = Self::nat_cmp(&Self::nat_shl(&r, 1), &divisor);
        if rounding == std::cmp::Ordering::Greater
            || (rounding == std::cmp::Ordering::Equal && rounded & 1 != 0)
        {
            rounded += 1;
        }
        if subnormal {
            return Ok(f64::from_bits(sign | rounded));
        }
        if rounded == 1u64 << 53 {
            rounded >>= 1;
            exponent += 1;
        }
        if exponent > 1023 {
            return Err(overflow());
        }
        let result = sign | (((exponent + 1023) as u64) << 52) | (rounded - (1u64 << 52));
        Ok(f64::from_bits(result))
    }
    #[inline(never)]
    fn compare_extended(&self, other: &Self) -> std::cmp::Ordering {
        use std::cmp::Ordering::{Less, Greater};
        // exact_parts canonicalizes every representable value to Small.
        // A Big value therefore lies outside the entire signed-i128 interval.
        match (&self.0, &other.0) {
            (IntRepr::Small(a), IntRepr::Small(b)) => a.cmp(b),
            (IntRepr::Small(_), IntRepr::Big { negative, .. }) => {
                if *negative { Greater } else { Less }
            }
            (IntRepr::Big { negative, .. }, IntRepr::Small(_)) => {
                if *negative { Less } else { Greater }
            }
            (IntRepr::Big { negative: a, digits: x },
             IntRepr::Big { negative: b, digits: y }) => {
                if a != b { return if *a { Less } else { Greater }; }
                if *a { Self::nat_cmp(y, x) } else { Self::nat_cmp(x, y) }
            }
        }
    }
}

impl std::cmp::Ord for Int {
    #[inline(always)]
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        if let (IntRepr::Small(a), IntRepr::Small(b)) = (&self.0, &other.0) {
            return a.cmp(b);
        }
        self.compare_extended(other)
    }
}
impl std::cmp::PartialOrd for Int {
    #[inline(always)]
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}
impl std::fmt::Display for Int {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        if let IntRepr::Small(n) = self.0 {
            return write!(formatter, "{}", n);
        }
        let magnitude = self.magnitude();
        let mut chunks = Vec::new();
        if magnitude.len() > 32 {
            let half = self.bit_length() / 2;
            Self::with_power_ladder(1_000_000_000, |powers| {
                if powers.is_empty() { powers.push(vec![1_000_000_000]); }
                let mut count = 1;
                while Self::nat_bits(&powers[count - 1]) * 2 - 1 <= half {
                    if count == powers.len() {
                        let next = Self::nat_mul(&powers[count - 1], &powers[count - 1]);
                        powers.push(next);
                    }
                    count += 1;
                }
                Self::nat_decimal_chunks(&magnitude, &powers[..count], &mut chunks);
            });
        } else {
            Self::nat_decimal_chunks(&magnitude, &[], &mut chunks);
        }
        if self.is_negative() {
            formatter.write_str("-")?;
        }
        if let Some(first) = chunks.pop() {
            write!(formatter, "{}", first)?;
        }
        for chunk in chunks.iter().rev() {
            write!(formatter, "{:09}", chunk)?;
        }
        Ok(())
    }
}
