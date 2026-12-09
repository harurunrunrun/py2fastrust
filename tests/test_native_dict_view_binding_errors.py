"""Caught binding TypeErrors of dict.keys/items/values (METH_NOARGS messages)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'd = {1: 2}\ntry:\n    d.keys(unexpected=1)\nexcept TypeError as error:\n    print(str(error))\n'),
    ('bigint', '', 'd = {1: 2}\ntry:\n    d.items(1)\nexcept TypeError as error:\n    print(str(error))\n'),
    ('i64', '', 'd = {1: 2}\ntry:\n    d.values(1)\nexcept TypeError as error:\n    print(str(error))\n'),
    ('bigint', '', 'd = {1: 2}\nseen = []\ntry:\n    d.items(seen.append(1), x=2)\nexcept TypeError as error:\n    print(str(error), seen)\n'),
)


class DictViewBindingErrors(unittest.TestCase):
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
