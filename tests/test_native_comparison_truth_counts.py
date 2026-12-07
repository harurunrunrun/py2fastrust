"""Chained comparisons and bool(a and b) truth-test each returned operand as CPython does."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''calls = []
class Decision:
    def __init__(self, v):
        self.v = v
    def __bool__(self):
        calls.append(self.v)
        return len(calls) > 1
class Candidate:
    def __lt__(self, other):
        return Decision('lt')
if Candidate() < Candidate() < Candidate():
    print("accepted")
print(calls)
calls.clear()
while Candidate() < Candidate() < Candidate():
    print('loop')
    break
print(calls)
calls.clear()
r = Candidate() < Candidate() < Candidate()
print(bool(r), calls)
calls.clear()
print(bool(Decision('a') and True), calls)
calls.clear()
print(bool(Decision('b') or Decision('c')), calls)
calls.clear()
print(bool(Decision('d') if True else 0), calls)
x, y = 3, 5
print(bool(x and y), bool(x - 3 or 0), 1 < x < y, bool(1 < x < y))
'''


class ComparisonTruthCounts(unittest.TestCase):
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
