"""List slice reads and assignments whose bounds may be an integer or None."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '1\n', 'index = int(input())\nstart = None if index < 0 else index\nprint([4, 8, 5][start:])\n'),
    ('i64', '-1\n', 'index = int(input())\nstart = None if index < 0 else index\nprint([4, 8, 5][start:])\n'),
    ('i64', '0\n', 'index = int(input())\nstart = None if index < 0 else index\nprint([4, 8, 5][start:])\n'),
    ('i64', '1\n', 'index = int(input())\nstep = None if index == 0 else index\nprint([4, 8, 5][::step])\n'),
    ('i64', '-1\n', 'index = int(input())\nstep = None if index == 0 else index\nprint([4, 8, 5][::step])\n'),
    ('i64', '0\n', 'index = int(input())\nstep = None if index == 0 else index\nprint([4, 8, 5][::step])\n'),
    ('i64', '1\n', 'index = int(input())\nstart = None if index < 0 else index\npath = [4, 8, 5]\npath[start:] = [7, 8]\nprint(path)\n'),
    ('i64', '-1\n', 'index = int(input())\nstart = None if index < 0 else index\npath = [4, 8, 5]\npath[start:] = [7, 8]\nprint(path)\n'),
    ('i64', '0\n', 'index = int(input())\nstart = None if index < 0 else index\npath = [4, 8, 5]\npath[start:] = [7, 8]\nprint(path)\n'),
    ('bigint', '2\n', 'index = int(input())\nstart = None if index < 0 else index\npath = [4, 8, 5]\npath[start:] = [7, 8]\nprint(path)\n'),
)


class OptionalSliceBounds(unittest.TestCase):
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
