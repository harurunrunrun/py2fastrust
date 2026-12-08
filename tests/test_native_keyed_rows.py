"""sort(key=len) over shared rows; groupby keys that are source instances compare by identity."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'a = [[1, 2], [3]]\na.sort(key=len)\nprint(a)\n'),
    ('i64', '3\n', 'n = int(input())\nrows = [[1, 2, 3][:k] for k in range(n, -1, -1)]\nrows.sort(key=len)\nprint(rows)\nrows.sort(key=len, reverse=True)\nprint(rows, sorted(rows, key=len)[0])\n'),
    ('bigint', '2\n', 'n = int(input())\nrows = [[1, 2, 3][:k] for k in range(n, -1, -1)]\nrows.sort(key=len)\nprint(rows)\nrows.sort(key=len, reverse=True)\nprint(rows, sorted(rows, key=len)[0])\n'),
    ('i64', '', 'from itertools import groupby\nclass Label:\n    def __init__(self, n):self.n=n\na,b=Label(1),Label(2)\nprint(len(list(groupby([1,1,0],lambda n:a if n else b))))\n'),
)


class KeyedRows(unittest.TestCase):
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
