"""List rich comparisons outside typed frames route to the class-frame comparator."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'print([1] == [1])\n'),
    ('i64', '', 'print([1] < [2])\n'),
    ('i64', '3\n', 'n = int(input())\nprint([1] == [1], [n] < [2], [1, 2] <= [1, n], [[1]] == [[1]], [1.5] != [1.5], [n] == [n, 1], [3] > [2, 9])\n'),
    ('bigint', '1\n', 'n = int(input())\nprint([1] == [1], [n] < [2], [1, 2] <= [1, n], [[1]] == [[1]], [1.5] != [1.5], [n] == [n, 1], [3] > [2, 9])\n'),
)


class ListComparisons(unittest.TestCase):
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
