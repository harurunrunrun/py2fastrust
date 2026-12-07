"""copy.copy dispatches a source class __copy__; deepcopy keeps its diagnostic."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from copy import copy, deepcopy
import copy as copymod
class Plan:
    def __init__(self, steps):
        self.steps = steps
    def __copy__(self):
        return Plan(list(self.steps) + [0])
a = Plan([1, 2])
b = copy(a)
print(b is a, b.steps, a.steps, copymod.copy(b).steps)
class Bare:
    def __copy__(self):
        return Bare()
x = Bare()
print(copy(x) is x)
print(copy([1, 2]), copy((3,)))
'''


class CopySlot(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64',):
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
