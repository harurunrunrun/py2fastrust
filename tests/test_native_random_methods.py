"""Random.uniform, gauss and choices follow CPython's formulas over the MT stream."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


METHODS = '''import random
rng = random.Random(7)
print(rng.gauss(0, 1), rng.gauss(), rng.gauss(2.5, 0.5), rng.gauss(mu=1, sigma=3))
print(rng.uniform(1, 5), rng.uniform(0.5, -2.0))
cand = [(1, 2), (3, 4), (5, 6)]
print(rng.choices(cand, [1, 2, 3])[0], rng.choices(cand, k=4), rng.choices([1.5, 2.5], cum_weights=[0.2, 1.0], k=3))
print(rng.choices(cand, weights=[0.1, 0.0, 5], k=5), rng.choices((9, 8, 7)))
random.seed(3)
print(random.gauss(1, 2), random.uniform(3, 4), random.choices(range(5) and [0, 1, 2], k=2))
rng.seed(7)
print(rng.gauss(0, 1))
for bad in ([1, 2], [0, 0, 0]):
    try:
        rng.choices(cand, bad)
    except ValueError as e:
        print('ValueError', e)
try:
    rng.choices(cand, [1, 1, 1], cum_weights=[1, 2, 3])
except TypeError as e:
    print('TypeError', e)
'''

# Items selected by sample or choices form a fresh list that can be indexed.
EXPOVARIATE = '''import random
def main():
    r = random.Random(3)
    e = r.expovariate
    print(r.expovariate(1 / 40.0), r.expovariate(), e(2), random.Random(1).expovariate(-0.5))
    random.seed(4)
    print(random.expovariate(3.0), random.expovariate(lambd=2))
    try:
        r.expovariate(0)
    except ZeroDivisionError as x:
        print("ZeroDivisionError", x)
main()
'''

INDEXED = '''import random
rng = random.Random(7)
cand = [(1, 2), (3, 4), (5, 6)]
print(rng.choices(cand, [1, 2, 3])[0])
print(rng.choices(cand, weights=[0.1, 0.0, 5], k=5))
print(rng.sample(cand, 2)[0], rng.choices(cand)[-1][1])
'''


# Range populations with arbitrary-precision bounds (bigint mode).
BIG_RANGES = '''import random
rng = random.Random(214)
print(rng.sample(range(1, 7), 2), rng.sample(range(10, 0, -3), 3), rng.choices(range(5), k=4))
print(rng.sample([4, 5, 6], 2), rng.sample(range(10**20, 10**20 + 9), 2), rng.choices([1, 2], k=3))
print(rng.sample(range(10**25, -10**25, -10**24), 4))
'''


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class RandomMethods(unittest.TestCase):
    def compare(self, source, integer='i64'):
        result = transpile(source, TranspileOptions(arithmetic='python', license='none', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=30)
        with tempfile.TemporaryDirectory(prefix='pytors-random-methods-') as directory:
            path = Path(directory) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            actual = subprocess.run([str(path.with_suffix(''))], capture_output=True, text=True, timeout=30)
        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)

    def test_uniform_gauss_and_choices(self):
        self.compare(METHODS)

    def test_expovariate(self):
        self.compare(EXPOVARIATE)

    def test_selected_lists_are_indexable(self):
        self.compare(INDEXED)

    def test_bigint_range_populations(self):
        self.compare(BIG_RANGES, 'bigint')


if __name__ == '__main__':
    unittest.main()
