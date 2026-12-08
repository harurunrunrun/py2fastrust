"""Padding converts the width before the fill; list.index rejects explicit None bounds."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('bigint', '', "for name in ('center', 'ljust', 'rjust'):\n    for width in (-(1 << 100), 5):\n        for fill in ('xy', '*'):\n            try:\n                print(('A'.center(width, fill) if name == 'center' else 'A'.ljust(width, fill) if name == 'ljust' else 'A'.rjust(width, fill)))\n            except OverflowError as e:\n                print('width', str(e))\n            except TypeError as e:\n                print('fill', str(e))\n"),
    ('i64', '', 'values = [3, 4]\ntry:\n    print(values.index(4, 0, None))\nexcept TypeError as e:\n    print(str(e))\n'),
    ('i64', '', 'values = [3, 4, 3]\ntry:\n    print(values.index(3, 0, None))\nexcept TypeError as e:\n    print(str(e))\ntry:\n    print(values.index(3, None))\nexcept TypeError as e:\n    print(str(e))\nprint(values.index(3, 1), values.index(3, 1, 3))\n'),
    ('bigint', '', 'values = [3, 4, 3]\ntry:\n    print(values.index(3, 0, None))\nexcept TypeError as e:\n    print(str(e))\ntry:\n    print(values.index(3, None))\nexcept TypeError as e:\n    print(str(e))\nprint(values.index(3, 1), values.index(3, 1, 3))\n'),
)


class ArgumentOrder401(unittest.TestCase):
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
