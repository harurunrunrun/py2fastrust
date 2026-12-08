"""complex equality, unary +/- on int-or-float unions, math.perm with None, random.uniform."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3\n', 'column = int(input())\npoint = column + 0j\nprint(point == column)\n'),
    ('i64', '3\n', 'column = int(input())\npoint = column + 1j\nprint(point == column + 1j)\n'),
    ('i64', '1\n', 'n = int(input())\nz = complex(n, 0)\nw = complex(n, 1)\nprint(z == n, w == n, z != n, z == float(n), w == w, z == complex(n, 0), z == "x", n == z, 2**53 + 1 == complex(2**53 + 1, 0), z == True)\n'),
    ('bigint', '3\n', 'n = int(input())\nz = complex(n, 0)\nw = complex(n, 1)\nprint(z == n, w == n, z != n, z == float(n), w == w, z == complex(n, 0), z == "x", n == z, 2**53 + 1 == complex(2**53 + 1, 0), z == True)\n'),
    ('i64', '1\n', 'flag=int(input())!=0\nvalue=1 if flag else 0.25\nprint(-value)\n'),
    ('i64', '0\n', 'flag=int(input())!=0\nvalue=1 if flag else 0.25\nprint(-value)\n'),
    ('i64', '-2\n', 'exponent=int(input())\nprint(-(10**exponent))\n'),
    ('bigint', '-2\n', 'exponent=int(input())\nprint(-(10**exponent))\n'),
    ('i64', '5\n', 'n = int(input())\nv = n if n > 2 else n / 4\nw = -v\nprint(w, +v, -(-v), [-x for x in [v, 2.5, n]])\n'),
    ('i64', '1\n', 'n = int(input())\nv = n if n > 2 else n / 4\nw = -v\nprint(w, +v, -(-v), [-x for x in [v, 2.5, n]])\n'),
    ('i64', '0\n', 'from math import perm\n\nwidth = None if int(input()) == 0 else 2\nprint(perm(5, width))\n'),
    ('bigint', '1\n', 'from math import perm\n\nwidth = None if int(input()) == 0 else 2\nprint(perm(5, width))\n'),
    ('i64', '', 'import random\nprint(random.Random(1).uniform(1.0,2.0))\n'),
    ('i64', '', 'import random\nrandom.seed(1)\nprint(random.uniform(1.0,2.0))\n'),
)


class NumericEdges(unittest.TestCase):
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
