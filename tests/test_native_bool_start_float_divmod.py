"""Float sums with a bool start, and divmod mixing a BigInt with a float."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '1.5 2\n', 'print(sum([1.5], True))\nprint(sum([1.5, 2], False), sum([2, 0.25], True))\nx=[float(v) for v in input().split()]\nprint(sum(x, True), sum([], True) if not x else 0, sum([v for v in x if v > 100], True))\n'),
    ('bigint', '1.5 2\n', 'print(sum([1.5], True))\nprint(sum([1.5, 2], False), sum([2, 0.25], True))\nx=[float(v) for v in input().split()]\nprint(sum(x, True), sum([], True) if not x else 0, sum([v for v in x if v > 100], True))\n'),
    ('i64', '1.5 2\n', 'x=[float(v) for v in input().split()]\nprint(sum((v for v in x), True), sum((v for v in x if v > 9), True))\n'),
    ('bigint', '7\n', 'n=int(input())\nprint(divmod(n, 0.5), divmod(7.5, n), divmod(-n, 2.5))\ntry:\n    divmod(10**400, 1.5)\nexcept OverflowError as error:\n    print(error)\n'),
    ('i64', '7\n', 'n=int(input())\nprint(divmod(n, 0.5), divmod(7.5, n), divmod(-n, 2.5))\n'),
)


class BoolStartFloatDivmod(unittest.TestCase):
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
