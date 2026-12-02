"""random.sample and Random.sample follow CPython's selection and MT stream."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


SOURCE = '''import random
rng = random.Random(12345)
out = []
for t in range(40):
    n = t * 7 + 1
    k = min(n, t % 9)
    out.append(rng.sample(range(1, n + 1), k))
    out.append(rng.sample(list(range(n)), min(n, 2)))
    out.append(rng.sample(range(0, 3 * n, 3), min(n, k + 1)))
random.seed(7)
out.append(random.sample(range(1000), 30))
out.append(random.sample([5, 6, 7], 3))
try:
    rng.sample(range(3), 4)
except ValueError as error:
    out.append(str(error))
print(out)
print(rng.random())
'''


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class RandomSample(unittest.TestCase):
    def test_matches_cpython_selection_errors_and_stream(self):
        result = transpile(SOURCE, TranspileOptions(arithmetic='python', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', SOURCE], capture_output=True, text=True, timeout=30)
        with tempfile.TemporaryDirectory(prefix='pytors-sample-') as directory:
            path = Path(directory) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            actual = subprocess.run([str(path.with_suffix(''))], capture_output=True, text=True, timeout=30)
        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)

    def test_counts_argument_is_reported(self):
        result = transpile('import random\nprint(random.sample(["a", "b"], 2, counts=[1, 2]))\n', TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].code, 'E006')


if __name__ == '__main__':
    unittest.main()
