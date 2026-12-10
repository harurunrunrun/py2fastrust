"""math.pow follows math_pow_impl for NaN and infinite operands (signs included)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "import math\nnan = math.copysign(math.nan, -1.0)\ninf = math.inf\nvalues = [nan, math.nan, inf, -inf, 0.0, -0.0, 1.0, -1.0, 0.5, -0.5, 2.0, -2.0, 3.0]\nfor x in values:\n    row = []\n    for y in values:\n        try:\n            r = math.pow(x, y)\n            row.append(repr(r) + ('-' if math.copysign(1.0, r) < 0 else '+'))\n        except ValueError:\n            row.append('V')\n        except OverflowError:\n            row.append('O')\n    print(' '.join(row))\n"),
    ('i64', '', "import math\nnan = math.copysign(math.nan, -1.0)\ninf = math.inf\nvalues = [nan, math.nan, inf, -inf, 0.0, -0.0, 1.0, -1.0, 0.5, -0.5, 2.0, -2.0, 3.0]\nfor x in values:\n    row = []\n    for y in values:\n        try:\n            r = math.pow(x, y)\n            row.append(repr(r) + ('-' if math.copysign(1.0, r) < 0 else '+'))\n        except ValueError:\n            row.append('V')\n        except OverflowError:\n            row.append('O')\n    print(' '.join(row))\nprint(hash(1))\n"),
    ('i64', '', 'import math\nnan = math.copysign(math.nan, -1.0)\nprint(math.copysign(1.0, math.pow(nan, 1.0)))\n'),
    ('i64', '', 'print(pow(2, 3))\nfrom math import pow\nprint(pow(2, 3))\ncopy = pow\nprint(copy(2, 3))\n'),
    ('bigint', '', 'from math import copysign, pow\nnan = copysign(float("nan"), -1.0)\nprint(copysign(1.0, pow(nan, 1.0)))\n'),
)


class MathPowSpecials(unittest.TestCase):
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
