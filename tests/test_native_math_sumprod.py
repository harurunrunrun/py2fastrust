"""math.sumprod follows CPython's int, triple-length float and generic paths."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from math import sumprod
import math
print(sumprod([1.5, 2.0], [2, 3]))
print(sumprod([1, 2, 3], [4, 5, 6]), sumprod([True, False], [True, True]))
print(sumprod([0.1] * 10, [0.1] * 10), math.sumprod((1e308, 1e308, 1.0), (10.0, -10.0, 2.0)))
n = int(input())
xs = [(i * 7919 % 1009) / 37.0 - 13.5 for i in range(n)]
ys = [(i * 104729 % 997) * 1e-3 for i in range(n)]
zs = [i * i - 50 for i in range(n)]
print(sumprod(xs, ys), sumprod(xs, zs), sumprod(zs, zs), sumprod([1e200, 3.0], [1e200, 2.0]))
print(sumprod(xs[:0], ys[:0]), sumprod(zs[:0], zs[:0]))
try:
    print(sumprod([1.0, 2.0], [1, 2, 3]))
except ValueError as e:
    print('ValueError', e)
'''


class MathSumprod(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64', 'i128', 'bigint'):
            with self.subTest(integer=integer):self.check(integer)

    def check(self, integer):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input='300\n', capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input='300\n', capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
