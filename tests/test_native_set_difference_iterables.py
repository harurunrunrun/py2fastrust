"""set.difference/difference_update with iterable and multiple operands keep CPython's table layout."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''s0 = {1, 2, 3}
s0.difference_update({1}, {2})
print(sorted(s0))
print(sorted({1, 2, 3}.difference([1, 2])))
s = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}
a, b = {1, 2}, {3}
s.difference_update(a, b)
print(s)
t = set(range(40))
u = t.difference(range(0, 40, 3), {5, 7})
print(u, t == set(range(40)))
t.difference_update(range(35), [100])
print(t)
w = {'x', 'y'}
w.difference_update('xz')
print(w)
'''


class SetDifferenceIterables(unittest.TestCase):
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
