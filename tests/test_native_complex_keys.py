"""Builtin complex values as dictionary and set keys: equal to int and float keys when the imaginary part is zero."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3\n', 'column = int(input())\npoint = column + 0j\nscores = {point: 7}\nprint(scores[column])\n'),
    ('bigint', '3\n', 'column = int(input())\npoint = column + 0j\nscores = {point: 7}\nprint(scores[column])\n'),
    ('i64', '3\n', 'column = int(input())\nfrontier = {column}\nprint(column + 0j in frontier)\n'),
    ('bigint', '3\n', 'column = int(input())\nfrontier = {column}\nprint(column + 0j in frontier)\n'),
    ('i64', '3\n', 'c = int(input())\nd = {c + 2j: "a", c: "b", c + 0j: "c", 0.5 + 0j: "h"}\nprint(d, d[c], d[c + 2j], (c + 2j) in d, 2j in d, d.get(0.5), len(d))\n'
                    's = {c + 1j, c, c * 1.0 + 0j}\nprint(len(s), (c + 1j) in s, float(c) in s, c - 1j in s)\n'
                    'e = {c: 1}\nprint(e.get(c + 0j), e.get(c + 1j), e.get(c + 0.5 + 0j))\nd[c + 2j] += "z"\ndel d[c * 1.0]\nprint(d)\n'),
)


class ComplexKeys(unittest.TestCase):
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
