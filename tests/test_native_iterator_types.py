"""type() of native iterators whose builtin class does not depend on runtime values."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "items = map(abs, [-1])\nprint(type(items).__name__)\nprint(type(zip([1], [2])).__name__, type(filter(None, [1])).__name__, type(enumerate([1])).__name__)\nit = iter([1, 2])\nprint(type(it).__name__, type(iter((1, 2))).__name__, type(iter({1: 2})).__name__, type(iter({3})).__name__, type(iter(b'ab')).__name__)\nprint(next(it), list(items))\n"),
    ('bigint', '', 'items = map(abs, [-1])\nprint(type(items) is map, type(items) == zip, type(items))\nit=iter([1])\nprint(type(it))\n'),
)


class IteratorTypes(unittest.TestCase):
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
