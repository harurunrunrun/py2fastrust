"""Element-wise bitwise list update loops keep Python results, bindings and errors."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''import sys


def main():
    data = sys.stdin.read().split()
    n = int(data[0])
    width = int(data[1])
    rows = []
    for i in range(n):
        row = [0] * width
        for j in range(width):
            row[j] = int(data[2 + i * width + j])
        rows.append(row)
    for i in range(n):
        pivot = rows[i]
        for k in range(n):
            row = rows[k]
            if k != i:
                for w in range(width):
                    row[w] ^= pivot[w]
            else:
                for w in range(1, width):
                    row[w] |= row[w]
    print(rows)
    row = rows[0]
    other = rows[1]
    for w in range(1, width - 1):
        row[w] |= other[w]
    print(row, w)
    for w in range(0):
        row[w] &= other[w]
    print(w)
    for w in range(2, 3):
        row[w] &= other[w]
    print(row, w)
    for w in range(-2, 2):
        row[w] ^= other[w]
    print(row, w)
    for w in range(width):
        row[w] ^= row[w]
    print(row, w)
    for w in range(2, width + int(data[-1])):
        row[w] ^= other[w]
    print(row, w)


main()
'''


class FusedListLoops(unittest.TestCase):
    def run_case(self, data):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertGreaterEqual(result.rust_source.count('try_borrow_mut()'), 6)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input=data, capture_output=True, text=True, timeout=60)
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
        self.assertEqual(actual.returncode, expected.returncode)
        self.assertEqual(actual.stderr.strip().splitlines()[-1:], expected.stderr.strip().splitlines()[-1:])

    def test_valid_ranges(self):
        self.run_case('3 5\n1 2 3 4 5\n9 8 7 6 5\n-1 0 1 -4 64\n0\n')

    def test_index_error_after_partial_update(self):
        # The last loop updates indices 2..4 and then fails at index 5.
        self.run_case('3 5\n1 2 3 4 5\n9 8 7 6 5\n-1 0 1 -4 64\n2\n')



DOT_PRODUCT = '''def dot(left, right, start, stop):
    row = left[0]
    column = right[0]
    total = 7
    i = -77
    for i in range(start, stop):
        total += row[i] * column[i]
    print(total, i)


start, stop = map(int, input().split())
rows = [[2, -3, 4, 500000000]]
other = [[-5, 6, 7, 500000000]]
dot(rows, other, start, stop)
dot(rows, rows, start, stop)
'''


class FusedProductSumLoops(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_shared_rows(self):
        for integer in ('i64', 'i128'):
            with self.subTest(integer=integer), tempfile.TemporaryDirectory() as directory:
                opts = TranspileOptions(license='none', arithmetic='python', integer=integer, compact=False)
                result = transpile(DOT_PRODUCT, opts)
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('.iter().zip(', result.rust_source)
                self.assertIn('.fold(', result.rust_source)
                (Path(directory) / 'main.rs').write_text(result.rust_source)
                built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                       capture_output=True, text=True, timeout=600)
                self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                for stdin in ('0 4', '1 4', '2 3', '3 2', '-3 2', '0 5'):
                    with self.subTest(bounds=stdin):
                        expected = subprocess.run([sys.executable, '-c', DOT_PRODUCT], input=stdin, capture_output=True,
                                                  text=True, timeout=60)
                        actual = subprocess.run([str(Path(directory) / 'main')], input=stdin,
                                                capture_output=True, text=True, timeout=60)
                        self.assertEqual(actual.returncode, expected.returncode)
                        self.assertEqual(actual.stdout, expected.stdout)
                        self.assertEqual(actual.stderr.strip().splitlines()[-1:],
                                         expected.stderr.strip().splitlines()[-1:])


MULTIPLY_ADD = """def update(left, right, destination, count, modulus):
    values = [-11, 2, 3, -7, 5, -8, 5, -3, 2]
    i = -99
    for i in range(count):
        values[destination + i] = (values[destination + i] + values[left + i] * values[right + i]) % modulus
    print(i, values)


left, right, destination, count, modulus = map(int, input().split())
update(left, right, destination, count, modulus)
"""

MULTIPLY_ADD_CLASS = MULTIPLY_ADD.replace(
    'def update(left, right, destination, count, modulus):\n    values = [-11, 2, 3, -7, 5, -8, 5, -3, 2]',
    'class Box:\n    def __init__(self):\n        self.values = [-11, 2, 3, -7, 5, -8, 5, -3, 2]\n\n'
    'def update(box, left, right, destination, count, modulus):\n    values = box.values',
).replace('\nupdate(left,', '\nbox = Box()\nupdate(box, left,')


class FusedMultiplyAddLoops(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_scaled_updates_between_owned_matrix_rows(self):
        source = """MOD = 7
i, j, start, stop, scale, dynamic = map(int, input().split())
left = [[0] * 4 for _ in range(2)]
right = [[1] * 4 for _ in range(2)]
left[0][0] = -7
right[1][3] = -2
col = -99
for col in range(start, stop):
    left[i][col] = (left[i][col] + scale * right[j][col]) % MOD
for pos in range(start, stop):
    left[i][pos] = (left[i][pos] + scale * right[j][pos]) % dynamic
print(col, left[0][0], left[0][1], left[1][2], left[1][3], right[1][3])
"""
        cases = ('0 0 0 4 -5 7', '1 1 1 4 3 13', '-1 0 0 3 3 7',
                 '0 1 -1 2 3 7', '0 0 1 7 3 7', '2 1 0 0 3 7', '2 0 0 3 3 7',
                 '0 0 0 3 3 0', '0 1 0 3 3 -7')
        for integer in ('i64', 'i128'):
            with self.subTest(integer=integer), tempfile.TemporaryDirectory() as directory:
                options = TranspileOptions(license='none', arithmetic='python', integer=integer, compact=False)
                result = transpile(source, options)
                self.assertTrue(result.success, result.diagnostics)
                self.assertEqual(result.rust_source.count('.get_mut(usize::try_from('), 2)
                path = Path(directory) / 'main.rs'
                exe = Path(directory) / 'main'
                path.write_text(result.rust_source)
                built = subprocess.run(['rustc', '--edition=2021', '-O', path, '-o', exe],
                                       capture_output=True, text=True, timeout=180)
                self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                for stdin in cases:
                    with self.subTest(stdin=stdin):
                        expected = subprocess.run([sys.executable, '-c', source], input=stdin,
                                                  capture_output=True, text=True, timeout=60)
                        actual = subprocess.run([exe], input=stdin, capture_output=True, text=True, timeout=60)
                        self.assertEqual(actual.returncode, expected.returncode)
                        self.assertEqual(actual.stdout, expected.stdout)
                        if expected.returncode:
                            self.assertEqual(actual.stderr.strip().splitlines()[-1].split(':')[0],
                                             expected.stderr.strip().splitlines()[-1].split(':')[0])

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_spans(self):
        cases = ('0 3 6 3 13', '6 3 0 3 7', '0 6 3 3 7', '0 0 6 3 13',
                 '0 1 2 6 13', '2 0 0 6 13', '1 0 1 5 13', '0 3 6 3 -13', '0 3 6 0 0', '0 3 6 3 0',
                 '-3 3 0 3 13', '0 3 6 4 13')
        product = 'values[left + i] * values[right + i]'
        unmodulated = MULTIPLY_ADD.replace(f'= (values[destination + i] + {product}) % modulus',
                                           f'+= {product}')
        scaled = 'scale * values[left + i] + values[right + i] * 7'
        scaled_scalar = MULTIPLY_ADD.replace(product, scaled).replace('    i = -99', '    scale = -3\n    i = -99')
        scaled_class = MULTIPLY_ADD_CLASS.replace(product, scaled).replace('    i = -99', '    scale = -3\n    i = -99')
        update = f'(values[destination + i] + {product}) % modulus'
        single_scaled_scalar = MULTIPLY_ADD.replace(product, 'right * values[left + i]')
        single_scaled_class = MULTIPLY_ADD_CLASS.replace(f'= {update}', '+= values[left + i] * right')
        copy_scalar = MULTIPLY_ADD.replace(update, 'values[left + i]')
        copy_class = MULTIPLY_ADD_CLASS.replace(update, 'values[left + i]')
        reduce_scalar = MULTIPLY_ADD.replace(f'= {update}', '%= modulus')
        reduce_class = MULTIPLY_ADD_CLASS.replace(f'= {update}', '%= modulus')
        scalar_increment = MULTIPLY_ADD.replace(f'= {update}', '+= 100').replace('values[destination + i]', 'values[i]')
        class_increment = MULTIPLY_ADD_CLASS.replace(f'= {update}', '+= modulus')
        conditional = 'values[destination + i] + left'
        conditional = f'{conditional} - modulus if {conditional} >= modulus else {conditional}'
        conditional_scalar = MULTIPLY_ADD.replace(update, conditional)
        conditional_class = MULTIPLY_ADD_CLASS.replace(update, conditional)
        variants = (
            ('scalar', MULTIPLY_ADD, 'native_multiply_add_span::<true>('),
            ('class', MULTIPLY_ADD_CLASS, 'native_multiply_add_span::<true>('),
            ('unmodulated', unmodulated, 'native_multiply_add_span::<false>('),
            ('scaled scalar', scaled_scalar, 'if native_scaled_add_span('),
            ('scaled class', scaled_class, 'Ok(native_scaled_add_span('),
            ('single scaled scalar', single_scaled_scalar, 'if native_single_scaled_add_span::<true>('),
            ('single scaled class', single_scaled_class, 'Ok(native_single_scaled_add_span::<false>('),
            ('copy scalar', copy_scalar, 'if native_copy_span('),
            ('copy class', copy_class, 'Ok(native_copy_span('),
            ('remainder scalar', reduce_scalar, 'if native_mod_reduce_span('),
            ('remainder class', reduce_class, 'Ok(native_mod_reduce_span('),
            ('increment scalar', scalar_increment, 'if native_add_scalar_span('),
            ('increment class', class_increment, 'Ok(native_add_scalar_span('),
            ('conditional scalar', conditional_scalar, 'if native_conditional_add_span('),
            ('conditional class', conditional_class, 'Ok(native_conditional_add_span('),
        )
        for label, source, emitted_call in variants:
            for integer in ('i64', 'i128'):
                with self.subTest(backend=label, integer=integer), tempfile.TemporaryDirectory() as directory:
                    opts = TranspileOptions(license='none', arithmetic='python', integer=integer, compact=False)
                    result = transpile(source, opts)
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertIn(emitted_call, result.rust_source)
                    (Path(directory) / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    for stdin in cases:
                        with self.subTest(arguments=stdin):
                            expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True,
                                                      text=True, timeout=60)
                            actual = subprocess.run([str(Path(directory) / 'main')], input=stdin,
                                                    capture_output=True, text=True, timeout=60)
                            self.assertEqual(actual.returncode, expected.returncode)
                            self.assertEqual(actual.stdout, expected.stdout)
                            self.assertEqual(actual.stderr.strip().splitlines()[-1:],
                                             expected.stderr.strip().splitlines()[-1:])


if __name__ == '__main__':
    unittest.main()
