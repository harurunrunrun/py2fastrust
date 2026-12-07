"""random.triangular, randbytes and getstate/setstate follow Lib/random.py and _randommodule.c."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from random import Random
import random
rng = Random(0)
state = rng.getstate()
left = rng.randrange(10)
rng.setstate(state)
print(left, rng.randrange(10), len(state[1]), state[0], state[1][-1], state[2])
rng.gauss(0, 1)
saved = rng.getstate()
a = rng.gauss(0, 1)
rng.setstate(saved)
print(a == rng.gauss(0, 1), saved[2] is None)
random.seed(3)
g = random.getstate()
x = random.random()
random.setstate(g)
print(x == random.random())
for version in (4, 2):
    try:
        Random().setstate((version, state[1], None))
        print('set', version)
    except ValueError as e:
        print(e)
try:
    Random().setstate((3, state[1][:5], None))
except ValueError as e:
    print(e)
import random
from random import Random
print(Random(0).randbytes(7).hex(), Random(1).randbytes(0), Random(2).randbytes(3).hex(), Random(3).randbytes(4).hex())
random.seed(9)
print(random.randbytes(9), len(Random(4).randbytes(100)))
try:
    Random(0).randbytes(-1)
except ValueError as e:
    print(e)
from random import Random
import random
r = Random(0)
print(Random(0).triangular(0, 4, 2), Random(0).expovariate(2))
print(r.triangular(), r.triangular(1.5, 2.5), r.triangular(10, 0, 3), r.triangular(3, 3, 3), r.triangular(-1.0, 1.0, 0.75))
random.seed(5)
print(random.triangular(0, 10), random.triangular(2, 2, 2))
'''


class RandomTriangular(unittest.TestCase):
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
