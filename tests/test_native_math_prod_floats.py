"""math.prod over float items or a float start (switching to doubles at the first float, as math_prod_impl does)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '1.5 4 0.1\n', 'import math\nprint(math.prod([1.5, 2.0]))\nprint(math.prod([2, 3], start=0.5))\nprint(math.prod([2, 1.5, 3]), math.prod([], start=2.5), math.prod([4, 5]))\nvalues = [float(x) for x in input().split()]\nprint(math.prod(values), math.prod(values, start=2.0))\nmixed = [2, 0.25] if len(values) > 1 else [3]\nprint(math.prod(mixed))\n'),
    ('bigint', '1e308 10\n', 'import math\nprint(math.prod([1.5, 2.0]))\nprint(math.prod([2, 3], start=0.5))\nprint(math.prod([2, 1.5, 3]), math.prod([], start=2.5), math.prod([4, 5]))\nvalues = [float(x) for x in input().split()]\nprint(math.prod(values), math.prod(values, start=2.0))\nmixed = [2, 0.25] if len(values) > 1 else [3]\nprint(math.prod(mixed))\n'),
    ('i64', '', 'import math\nprint(math.prod([1.5, 2.0]))\nprint(math.prod([2, 3], start=0.5))\n'),
)


class MathProdFloats(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer))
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
