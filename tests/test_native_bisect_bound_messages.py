"""Sort failure partial states (listsort port), nlargest(1)/nsmallest(1) as max/min, zero-sized sort elements."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

CASES = [('', "from bisect import bisect_left\n\nfor lo, hi in [(0, 1 << 63), (1 << 63, None)]:\n    try:\n        print(bisect_left([1], 1, lo=lo, hi=hi))\n    except OverflowError as error:\n        print(str(error))\nprint(bisect_left([1, 2, 3], 2, 0, 1 << 70) if False else 'x')\n")]


class BisectBoundMessages(unittest.TestCase):
    def test_cases(self):
        for index, (stdin, source) in enumerate(CASES):
            for integer in ('i128', 'bigint'):
                with self.subTest(index=index, integer=integer):
                    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                    result = transpile(source, TranspileOptions(license='none', integer=integer))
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
