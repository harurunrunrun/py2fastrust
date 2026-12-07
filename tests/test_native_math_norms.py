"""math.hypot, math.dist (CPython vector_norm) and math.ulp match CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = "from math import dist, hypot\nimport math\nprint(dist((0, 0), (3, 4)))\nprint(hypot(3, 4), hypot(), hypot(-2.5), hypot(1e-320, 1e-320), hypot(1e308, 1e308), hypot(1, 2, 3))\nprint(math.dist((1.5, 2.25, -3), (0.1, 7, 2)), math.hypot(0.1, 0.2), hypot(float('inf'), float('nan')))\nprint(math.ulp(1.0), math.ulp(0.0), math.ulp(-3.5), math.ulp(1.7976931348623157e308), math.ulp(5e-324), math.ulp(7))\nxs = [(i * 0.37, i * 1.1) for i in range(5)]\nprint(sum(dist(a, b) for a, b in zip(xs, xs[1:])))\n"

# A class definition selects the class-scope backend for the same statements.
CLASS_PROGRAM = "class Marker:\n    pass\n\n\n" + PROGRAM


class MathNorms(unittest.TestCase):
    def compare(self, program):
        result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', program], capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)

    def test_direct_and_class_scope(self):
        self.compare(PROGRAM)
        self.compare(CLASS_PROGRAM)

    def test_dimension_mismatch(self):
        program = "import math\nprint(math.dist((1, 2), (3, 4, 5)))\n"
        result = transpile(program, TranspileOptions(license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.returncode, 1)
        self.assertEqual(actual.stderr.strip().splitlines()[-1], 'ValueError: both points must have the same number of dimensions')


if __name__ == '__main__':
    unittest.main()
