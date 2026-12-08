"""Dictionary == and != follow dict_equal (sizes, then keys and identity-first values)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3\n', 'column = int(input())\nfirst = {column: 7}\nsecond = {column: 7}\nprint(first == second)\n'),
    ('i64', '3\n', 'column = int(input())\nfirst = {column: 7}\nsecond = {column: 7}\nprint(repr(first == second))\n'),
    ('i64', '3\n', "from collections import defaultdict, Counter\nn = int(input())\na = {n: 7, 2: 'x'}\nb = {2: 'x', n: 7}\nc = {n: 7}\nnan = float('nan')\nd = {1: nan}\nprint(a == b, a != b, a == c, c == {n: 8}, {} == {}, d == d, {1: nan} == {1: float('nan')})\ndd = defaultdict(int, {1: n})\nprint(dd == {1: n}, {1: n} == dd, Counter({1: n}) == {1: n}, {1: 1} == {1: 1.0}, {(1, 2): [n]} == {(1, 2): [n]})\n"),
    ('bigint', '5\n', "from collections import defaultdict, Counter\nn = int(input())\na = {n: 7, 2: 'x'}\nb = {2: 'x', n: 7}\nc = {n: 7}\nnan = float('nan')\nd = {1: nan}\nprint(a == b, a != b, a == c, c == {n: 8}, {} == {}, d == d, {1: nan} == {1: float('nan')})\ndd = defaultdict(int, {1: n})\nprint(dd == {1: n}, {1: n} == dd, Counter({1: n}) == {1: n}, {1: 1} == {1: 1.0}, {(1, 2): [n]} == {(1, 2): [n]})\n"),
)


class DictEquality(unittest.TestCase):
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
