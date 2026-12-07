"""str.maketrans and str.translate with dictionary tables, including inside loops."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''print(str.maketrans({'R': 'L'}))
print('RRD'.translate({ord('R'): 'L'}))
table = str.maketrans({'R': 'L', 'U': None, 'D': 'Up'})
print(str.maketrans({85: 'x', 1: None}))
print(table, 'RUDDER'.translate(table))
t2 = str.maketrans('abc', 'xyz', 'd')
print(t2, 'abcdabcd'.translate(t2), 'q'.maketrans('a', 'b'))
t3 = {ord('a'): 66, ord('b'): None}
print('aabbc'.translate(t3))
for bad in [{'ab': 'x'}]:
    try:
        str.maketrans(bad)
    except ValueError as e:
        print('ValueError', e)
try:
    str.maketrans('ab', 'c')
except ValueError as e:
    print('ValueError', e)
try:
    'a'.translate({97: 0x110000})
except ValueError as e:
    print('ValueError', e)
for v in [3, 4]:
    print(int.from_bytes(bytes([v]), 'big'), 'ab'.translate(str.maketrans('a', 'z')))
'''


class TextTranslate(unittest.TestCase):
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
