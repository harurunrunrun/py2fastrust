"""round() and divmod() producing float keys inside identity-sensitive containers."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '1.234\n', 'position = float(input())\ncell = round(position, 2)\noccupancy = {cell: 7}\nprint(occupancy[cell])\n'),
    ('i64', '1.25\n', 'position = float(input())\ncell, offset = divmod(position, 0.5)\noccupancy = {cell: 7}\nprint(occupancy[cell], offset)\n'),
    ('bigint', '1.25\n', 'position = float(input())\ncell, offset = divmod(position, 0.5)\noccupancy = {cell: 7}\nprint(occupancy[cell], offset)\n'),
    ('i64', '7.5\n', 'x = float(input())\nq, r = divmod(x, 2)\nd = {q: "a", divmod(x, -2.0)[1]: "b"}\nprint(d, d[3], divmod(7, 2.0), q in d, 3.0 in d)\n'
                      'n = x - x + float("nan")\nm, k = divmod(n, 1.0)\ns = {m}\nprint(m in s, k in s, len(s))\n'
                      'try:\n    divmod(x, 0.0)\nexcept ZeroDivisionError as error:\n    print("ZeroDivisionError", error)\n'),
)


class FloatKeyProducers(unittest.TestCase):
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
