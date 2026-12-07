"""deque and tuple count/index/remove find an identical NaN object, as CPython's identity shortcut does."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from collections import deque
n = float("nan")
m = float("nan")
d = deque([1.0, n, 2.5, n])
print(d.count(n), d.count(m), d.index(n), d.count(2.5))
d.remove(n)
print(len(d), d.index(n))
try:
    d.index(m)
except ValueError as exc:
    print(str(exc))
t = (n, 1.5, n)
print(t.count(n), t.count(m), t.index(n), (n,).count(n))
xs = tuple(float(v) for v in ['nan', '1', 'nan'])
print(xs.count(xs[0]), xs.index(xs[2]))
try:
    print((m,).index(n))
except ValueError as exc:
    print(str(exc))
'''


class SequenceSearchNanIdentity(unittest.TestCase):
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
