"""Sets of builtin float() of integers are proved NaN-free for ordered traversal."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3 10 17 5 -2 0\n', 'points=set()\nfor x in map(int,input().split()):\n    points.add(float(x%7))\nprint(sorted(points))\nkeys=set()\nfor x in [1, 2, 3]:\n    keys.add(float(x > 1))\nprint(sorted(keys))\n'),
    ('bigint', '3 10 17 5 -2 0\n', 'points=set()\nfor x in map(int,input().split()):\n    points.add(float(x%7))\nprint(sorted(points))\nkeys=set()\nfor x in [1, 2, 3]:\n    keys.add(float(x > 1))\nprint(sorted(keys))\n'),
)


class IntegralFloatSets(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer, arithmetic='python'))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
