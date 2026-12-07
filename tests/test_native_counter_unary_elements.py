"""Counter unary +/- and the lazy Counter.elements() cursor."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from collections import Counter
print(list(Counter([1, 1, 2]).elements()))
c = Counter({1: 2, 2: -1, 3: 0, 4: 5})
print(list((+c).items()), list((-c).items()), +Counter(), c)
d = Counter('abracadabra')
d.subtract('aaaaaaa')
print(+d, -d)
print(list(Counter([1, 1, 2]).elements()))
c = Counter({'a': 2, 'b': 0, 'c': -1, 'd': 3})
print(sorted(c.elements()), ''.join(c.elements()))
it = c.elements()
print(next(it), next(it))
c['e'] = 1
try:
    print(list(it))
except RuntimeError as e:
    print('RuntimeError', e)
for x in Counter('xyzzy').elements():
    print(x, end=' ')
print()
'''


class CounterUnaryElements(unittest.TestCase):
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
