"""sum() follows builtin_sum_impl's C long, compensated float and generic phases."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

CASES = [('7\n', "start = int(input())\nprint(sum([0.5], start), sum([0.5, 2], start), sum([], start))\nfirst = 1 << 63\nprint(sum([first, 1e40, -first, -1e40]))\nbase = 1 << 62\nprint(sum([base, base, 1e40, -(base * 2), -1e40]))\nprint(sum([1.0, 1e-17, -1.0]), sum([0.1] * 10), sum([1, 2, 3.5]), sum([True, 2.5]))\nprint(sum([1e308, 1e308, -1e308]), sum([float('inf'), -1e308]), sum([3, 4]), sum([0.5, base * 4, 0.25]))\nprint(sum(v / 3 for v in range(10)), sum([1 << 63, 0.5]), sum([2**70, 0.5]))\n")]


class SumPhases(unittest.TestCase):
    def test_cases(self):
        for index, (stdin, source) in enumerate(CASES):
            for integer in ('i128', 'bigint'):
                with self.subTest(index=index, integer=integer):
                    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                    result = transpile(source, TranspileOptions(license='none', integer=integer, arithmetic='python'))
                    self.assertTrue(result.success, result.diagnostics)
                    directory = Path(tempfile.mkdtemp())
                    try:
                        (directory / 'main.rs').write_text(result.rust_source)
                        built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory, capture_output=True, text=True, timeout=600)
                        self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                        actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                    finally:
                        shutil.rmtree(directory)
                    self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
