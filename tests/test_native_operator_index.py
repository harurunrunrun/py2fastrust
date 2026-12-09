"""operator.index over builtin int and bool values, with CPython binding and type errors."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '5\n', 'from operator import index\n\n\nprint(index(True), index(3))\nn = int(input())\nprint(index(n) * 2, index(n > 2), type(index(False)).__name__)\ntry:\n    index(1.5)\nexcept TypeError as error:\n    print(error)\n'),
    ('bigint', '2\n', 'from operator import index\n\n\nprint(index(True), index(3))\nn = int(input())\nprint(index(n) * 2, index(n > 2), type(index(False)).__name__)\ntry:\n    index(1.5)\nexcept TypeError as error:\n    print(error)\n'),
    ('i64', '', 'from operator import index\n\nprint(index(True), index(3))\n'),
)


class OperatorIndex(unittest.TestCase):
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
