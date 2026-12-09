"""issubclass over builtin, exception and single-inheritance source classes."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'print(issubclass(bool, int))\n'),
    ('i64', '', 'class Route:\n    pass\n\nclass Shortcut(Route):\n    pass\n\nprint(issubclass(Shortcut, Route))\n'),
    ('bigint', '', 'class Route:\n    pass\n\nclass Shortcut(Route):\n    pass\n\nclass Other:\n    pass\n\nprint(issubclass(bool, int))\nprint(issubclass(Shortcut, Route), issubclass(Route, Shortcut), issubclass(Other, (Route, Other)), issubclass(Shortcut, object))\nprint(issubclass(int, bool), issubclass(bool, (str, int)), issubclass(ValueError, Exception), issubclass(IndexError, LookupError), issubclass(LookupError, ValueError))\ntry:\n    issubclass(1, int)\nexcept TypeError as error:\n    print(error)\ntry:\n    issubclass(int, 1)\nexcept TypeError as error:\n    print(error)\nprint(issubclass(int, ()))\n'),
)


class Issubclass(unittest.TestCase):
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
