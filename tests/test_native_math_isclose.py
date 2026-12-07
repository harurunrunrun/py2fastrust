"""math.isclose follows CPython's tolerance checks and comparison order."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''import math
from math import isclose
print(math.isclose(1.0, 1.01, rel_tol=0.02), math.isclose(1.0, 1.0))
n = int(input())
xs = [i / 3 for i in range(n)]
print([isclose(x * 3, i) for i, x in enumerate(xs)])
print(isclose(1e-12, 0.0), isclose(1e-12, 0.0, abs_tol=1e-9), isclose(math.inf, math.inf), isclose(math.inf, 1e308, rel_tol=1.0))
print(isclose(True, 1), isclose(10, 11, rel_tol=0.1), isclose(math.nan, math.nan), isclose(1, 2, abs_tol=1, rel_tol=0.0))
try:
    isclose(1.0, 2.0, rel_tol=-1.0)
except ValueError as e:
    print('ValueError', e)
'''


class MathIsclose(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64', 'bigint'):
            with self.subTest(integer=integer):self.check(integer)

    def check(self, integer):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input='40\n', capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input='40\n', capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
