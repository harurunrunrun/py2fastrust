"""copy.copy/deepcopy of dicts and sets, and cached runtime-length tuple results."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from copy import copy, deepcopy
d = {1: 2, 3: 4}
e = copy(d)
e[5] = 6
print(copy({1: 2})[1], d, e, deepcopy(d), deepcopy(d) is d)
s = set(range(0, 100, 7)) | {-1, 2**40}
t = copy(s)
t.add(9)
print(s, t, deepcopy(s), len(deepcopy({'a', 'b'})))
w = {'x': (1, 'y')}
print(deepcopy(w), copy(w))
s = set()
for v in range(0, 400, 9):
    s.add(v)
for v in range(0, 400, 27):
    s.discard(v)
s.add(8 * 64 + 1)
print(s)
print(copy(s))
print(deepcopy(s))
d = {}
for v in range(20):
    d[v * 37 % 11] = v
del d[3]
print(deepcopy(d), copy(d))
from functools import cache
calls = []
@cache
def path(n):
    calls.append(n)
    return tuple(range(n))
print(path(3), path(3) is path(3), path(0), calls)
'''


class MappingCopiesCachedTuples(unittest.TestCase):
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
