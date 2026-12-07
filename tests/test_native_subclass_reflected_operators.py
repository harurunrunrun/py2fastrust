"""A right operand of a proper subclass gets its reflected operator first, as in CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''class Base:
    def __init__(self, v):
        self.v = v
    def __lt__(self, rhs):
        return False
    def __add__(self, rhs):
        return self.v + 100
    def __radd__(self, rhs):
        return -1
class Child(Base):
    def __gt__(self, rhs):
        return True
    def __radd__(self, rhs):
        return NotImplemented if self.v == 0 else self.v * 10
class Same(Base):
    pass
print(Base(1) < Child(2), Child(2) < Base(1), Base(1) + Child(2), Base(1) + Child(0), Base(3) + Same(4))
xs = [Base(5), Child(6), Child(0)]
for x in xs:
    print(Base(7) < x, Base(7) + x)
'''


class SubclassReflectedOperators(unittest.TestCase):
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
