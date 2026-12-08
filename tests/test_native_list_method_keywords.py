"""Keyword arguments to builtin list methods raise CPython's TypeError at run time."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'items=[1]\ntry:\n    items.append(object=1)\nexcept TypeError as exc:\n    print(str(exc))\n'),
    ('i64', '', 'items=[1]\ntry:\n    items.count(value=1)\nexcept TypeError as exc:\n    print(str(exc))\n'),
    ('i64', '', 'items=[1]\ntry:\n    items.index(1,start=0)\nexcept TypeError as exc:\n    print(str(exc))\n'),
    ('i64', '', 'items=[1]\ntry:\n    items.pop(index=0)\nexcept TypeError as exc:\n    print(str(exc))\n'),
)


class ListMethodKeywords(unittest.TestCase):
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
