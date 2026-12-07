"""itertools.groupby compares keys with the identity shortcut, so a reused NaN groups."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from itertools import groupby
value = float("nan")
other = float("nan")
_, part = next(groupby([value, value]))
print(len(list(part)))
print([(k == k, len(list(g))) for k, g in groupby([value, value, other, 1.0, 1.0, value])])
print([len(list(g)) for k, g in groupby([(value, 1), (value, 1), (other, 1)])])
print([len(list(g)) for k, g in groupby([3, 3, 4], key=lambda x: x / 0.5)])
'''


class GroupbyNanIdentity(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64', 'bigint'):
            with self.subTest(integer=integer):self.check(integer)

    def check(self, integer):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input='40\n', capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input='40\n', capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
