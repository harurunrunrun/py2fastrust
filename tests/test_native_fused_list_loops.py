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


if __name__ == '__main__':
    unittest.main()
