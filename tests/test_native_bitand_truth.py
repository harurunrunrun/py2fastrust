"""Truth tests of int & int read the operands in place and keep Python results."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''class Box:
    def __init__(self, mask):
        self.mask = mask

def main():
    trace = []
    def at(label, value):
        trace.append(label)
        return value
    big = 1 << 200
    values = [0, 1, 2, 3, -1, -2, 5, big, big + 1, big - 1, -big, -big - 1, (1 << 70) | 4, 1 << 64, (1 << 127) - 1]
    hits = []
    for x in values:
        row = 0
        for y in values:
            row = row * 2 + (1 if x & y else 0)
            if not (x & y):
                row += 1000
        hits.append(row)
    print(hits)
    box = Box(big | 8)
    seen = 0
    for t in [3, 200, 201, 64]:
        bit = 1 << t
        if box.mask & bit:
            print("has", t)
        else:
            box.mask |= bit
        seen += 1 if (box.mask & bit) and seen >= 0 else 0
    print(seen, box.mask & 15)
    if at("left", big) & at("right", 1 << 200):
        print(trace)
    n = big | 7
    count = 0
    while n & 7:
        n -= 1
        count += 1
    print(count, n & 7 or "zero")
main()
'''


COUNT = '''def main():
    big = 1 << 200
    values = [0, 1, 3, -1, -6, 255, big - 1, big | 5, -big, -big + 3, (1 << 64) - 1, 1 << 127, (1 << 70) + 9]
    out = []
    for x in values:
        for y in values:
            out.append((x & y).bit_count())
    print(out)
    print((big - 1 & (1 << 150) - 1).bit_count(), (values[2] & values[3]).bit_count())
main()
'''

# A module script without functions uses the direct integer backend.
SCRIPT_COUNT = '''big = 1 << 200
a = int(input())
b = int(input())
print((a & b).bit_count(), (big - 1 & a).bit_count(), (a & -b).bit_count(), (-a & -b).bit_count())
'''

# A class definition selects the class-scope backend for the same program.
CLASS_COUNT = "class Marker:\n    pass\n\n\n" + COUNT


class BitandTruth(unittest.TestCase):
    def test_bit_count(self):
        self.compare('bigint', True, COUNT, 'bitand_count(')
        self.compare('bigint', True, CLASS_COUNT, 'bitand_count(')
        for data in ('6\n3\n', '%d\n%d\n' % (2 ** 300 - 1, 2 ** 260 + 2 ** 70 + 5), '-12345678901234567890\n987654321987654321987\n'):
            self.compare('bigint', True, SCRIPT_COUNT, 'native_temp', data)

    def compare(self, integer, marker, program=PROGRAM, name='bitand_truth(', data=''):
        result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        self.assertEqual(name in result.rust_source, marker)
        if program is SCRIPT_COUNT:self.assertIn('.bitand_count(', result.rust_source)
        expected = subprocess.run([sys.executable, '-c', program], input=data, capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input=data, capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)

    def test_shifted_mask_truth(self):
        program = """class Marker:
    pass

rows = [(1 << 260) | 1, -(1 << 100), -3]
for i in range(len(rows)):
    for bit in [0, 31, 32, 127, 128, 259, 260, 1 << 150]:
        if rows[i] >> bit & 1:
            print(i, bit)
try:
    if 0 & (rows[0] >> -1):
        print("unreachable")
except ValueError:
    print("negative shift")
"""
        self.compare('bigint', True, program, '.shr_mask(')

    def test_in_place_bitops_between_integer_list_elements(self):
        program = """class Marker:
    pass

def update(values, offset, stop):
    for i in range(stop):
        if values[i] >> 180 & 1:
            values[i] ^= values[offset]
            values[i] |= values[-1]
            values[i] &= values[-2]

a = [(1 << 200) | (1 << 180), (1 << 180) | 5, -3, 7]
update(a, 0, 3)
print(a)
try:
    update([1 << 180], 5, 2)
except IndexError:
    print("bad read")
"""
        self.compare('bigint', True, program, '.bitop_assign(')

    def test_mask_selected_xor_preserves_indexing_and_loop_variable(self):
        program = """class Marker:
    pass

def update(rows, pivot, bit, start, stop, step):
    i = 99
    try:
        for i in range(start, stop, step):
            if i != pivot and rows[i] >> bit & 1:
                rows[i] ^= rows[pivot]
    except IndexError:
        print("bounds")
    except ValueError:
        print("shift")
    print(i, rows)

seed = [(1 << 200) | 1, (1 << 200) | 17, -3, 5, -(1 << 180), 0]
update(seed[:], 1, 0, 0, 6, 1)
update(seed[:], 0, 200, 1, 6, 1)
update(seed[:], 3, 127, 0, 6, 1)
update(seed[:], 2, 400, 0, 6, 1)
update(seed[:], 2, 1 << 150, 0, 6, 1)
update(seed[:], -1, 0, -2, 3, 1)
update(seed[:], 1, 0, 0, 7, 1)
update(seed[:], 6, 0, 0, 6, 1)
update(seed[:], 1, -1, 0, 6, 1)
update(seed[:], 1, -1, 1, 2, 1)
update(seed[:], 1, 0, 0, 6, 2)
update(seed[:], 1, 0, 6, 0, 1)
"""
        self.compare('bigint', True, program, 'class_masked_xor_span(')

    def test_bit_scan_resumes_on_the_current_list(self):
        program = """class Marker:
    pass

def use(rows, start, stop, step, bit):
    scan = (i for i in range(start, stop, step) if rows[i] >> bit & 1)
    try:
        print(next(scan, -9))
        rows[-1] = -1
        print(next(scan, -9), next(scan, -9))
    except IndexError:
        print("bounds")
    except ValueError:
        print("shift")

big = 1 << 200
rows = [0, big, -big, -big - 1, 0]
use(rows[:], 0, 5, 1, 200)
use(rows[:], 0, 5, 1, 199)
use(rows[:], 0, 5, 1, 600)
use(rows[:], 0, 5, 1, 1 << 130)
use(rows[:], 0, 5, 1, -1)
use(rows[:], 2, 2, 1, -1)
use(rows[:], -2, 3, 1, 0)
use(rows[:], 4, 0, -2, 200)
use(rows[:], 5, 7, 1, 1)
"""
        self.compare('bigint', True, program, 'class_retained_bit_scan(')

    def test_next_on_a_bit_scan_keeps_default_and_range_evaluation_order(self):
        program = """class Marker:
    pass

def default(rows):
    print("default", len(rows))
    rows[-1] = -1
    rows.append(-1)
    return "absent"

def scan(rows, bit, start, step):
    try:
        print(next((i for i in range(start, len(rows), step) if rows[i] >> bit & 1), default(rows)))
    except IndexError:
        print("bounds")
    except ValueError:
        print("shift")

scan([0, 0], 5, 0, 1)
scan([0, 0], -1, 2, 1)
scan([0, 0], -1, 0, 1)
scan([0, 0], 0, -5, 1)
scan([0, 0], 0, 0, 2)
scan([0, 0], 0, 0, 0)
print(next((j for j in range(0) if j % 2), 123))
"""
        self.compare('bigint', True, program, 'class_scan_bit_span(')

    def test_unit_bit_update_preserves_aliases_and_error_order(self):
        program = """class Marker:
    pass

def update(previous, rows, i, shift, bit):
    value = previous
    try:
        value |= (rows[i] >> shift & 1) << bit
    except ValueError:
        print("shift")
    except IndexError:
        print("bounds")
    except OverflowError:
        print("overflow")
    print(value, previous)

big = 1 << 256
update(41, [7], 0, 1, 3)
update(0, [-7], 0, 200, 127)
update(big | 1, [-7], 0, 200, 126)
update(big | 1, [-7], 0, 200, 512)
update(-big, [-7], 0, 200, 512)
update(5, [0], 0, 0, 1 << 120)
update(5, [0], 0, 0, -1)
update(5, [1], 0, 0, 1 << 120)
update(5, [1], 0, -1, 1 << 120)
update(5, [1], 7, -1, 1 << 120)
"""
        self.compare('bigint', True, program, '.or_shifted_bit(')

    def test_additive_spans_preserve_overlapping_rows_and_partial_updates(self):
        program = """class Marker:
    pass

def update(first, second, lo, hi, step, modulus):
    i = -7
    try:
        for i in range(lo, hi):
            first[i] = (first[i] + first[i - step]) % modulus
            second[i] = (second[i] - second[i - step]) % modulus
    except IndexError:
        print("bounds")
    except ZeroDivisionError:
        print("zero")
    print(first, second, i)

a = [2, -4, 7, 5, -13, 3]
b = [4, 7, 1, 0, -7, 5]
update(a[:], b[:], 3, 6, 3, 7)
update(a[:], b[:], 0, 2, -3, 5)
update(a[:], b[:], 1, 5, 1, 11)
update(a[:], b[:5], 3, 6, 3, 7)
update(a[:], b[:], -2, 2, 1, 7)
update(a, a, 3, 6, 3, 7)
update(a[:], b[:], 3, 6, 3, 0)
update(a[:], b[:], 3, 3, 3, 0)
"""
        for mode in ('i64', 'i128'):
            self.compare(mode, True, program, 'native_additive_update(')

    def test_independent_product_span_preserves_aliases_and_partial_writes(self):
        program = """class Marker:
    pass

def update(out, a, b, lo, hi, modulus):
    i = 99
    try:
        for i in range(lo, hi):
            out[i] = (out[i] + a[i] * b[i]) % modulus
    except IndexError:
        print("bounds")
    except ZeroDivisionError:
        print("zero")
    print(i, out, a, b)

a = [1, -8, 13, -11]
b = [3, 7, 2, -23]
out = [6, -5, 17, 20]
update(out[:], a, b, 0, 4, 19)
update(out[:], a, a, 0, 4, 17)
update(out, out, b, 0, 4, 13)
update(out[:], a[:2], b, 0, 4, 19)
update(out[:], a, b, -2, 4, 19)
update(out[:], a, b, 0, 4, -7)
update(out[:], a, b, 0, 4, 0)
update(out[:], a, b, 2, 2, 0)
"""
        for mode in ('i64', 'i128'):
            self.compare(mode, True, program, 'native_independent_product')

    def test_bitwise_spans_and_scalar_fallback(self):
        program = """class Marker:
    pass

def update(values, left, right, start, stop, step):
    i = 99
    try:
        for i in range(start, stop, step):
            values[left + i] ^= values[right + i]
    except IndexError:
        print("bounds")
    print(i, values)

update([2, 4, 8, 1, 2, 3], 3, 0, 0, 3, 1)
update([2, 4, 8, 1, 2, 3], 0, 3, 1, 3, 1)
update([2, 4, 8, 1, 2, 3], 1, 0, 0, 3, 1)
update([2, 4, 8, 1, 2, 3], 0, 4, 0, 3, 1)
update([2, 4, 8, 1, 2, 3], -3, 1, 0, 2, 1)
update([2, 4, 8, 1, 2, 3], 0, 4, 2, 0, 1)
update([2, 4, 8, 1, 2, 3], 0, 3, 0, 3, 2)
"""
        for mode in ('i64', 'i128'):
            self.compare(mode, True, program, 'class_bitwise_span(')

    def test_bigint(self):
        self.compare('bigint', True)

    def test_modular_spans_keep_remainder_and_scalar_errors(self):
        program = """class Marker:
    pass

def update(a, left, right, scale, modulus, end):
    i = 100
    try:
        for i in range(end):
            a[left + i] = (1 + a[left + i] - scale * a[right + i]) % modulus
    except ZeroDivisionError:
        print("zero divisor")
    except IndexError:
        print("out of bounds")
    print(i, a)

update([1, 2, 3, 4, 5, 6], 0, 3, 4, 7, 3)
update([1, 2, 3, 4, 5, 6], 3, 0, 4, -7, 3)
update([1, 2, 3, 4, 5, 6], 1, 0, 4, 7, 3)
update([1, 2, 3, 4, 5, 6], 0, 4, 4, 7, 3)
update([1, 2, 3, 4, 5, 6], 3, 0, 4, 0, 3)
update([1, 2, 3, 4, 5, 6], 3, 0, 4, 0, 0)
"""
        for mode in ('i64', 'i128'):
            self.compare(mode, True, program, 'class_modular_span(')


if __name__ == '__main__':
    unittest.main()
