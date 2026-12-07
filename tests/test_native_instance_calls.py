"""Direct calls of source instances dispatch their class __call__ (slot_tp_call)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''class Score:
    def __init__(self, k):
        self.k = k
        self.calls = 0
    def __call__(self, x, bonus=0):
        self.calls += 1
        return self.k * x + bonus
print(Score(3)(2))
s = Score(5)
print(s(1), s(2, bonus=7), s(x=3), s.calls)
class Child(Score):
    def __call__(self, x, bonus=0):
        return -x
items = [Score(2), Child(1)]
for f in items:
    print(f(4))
class Plain:
    def __call__(self, x):
        return 3 * x
print(Plain()(2))
'''


class InstanceCalls(unittest.TestCase):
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
