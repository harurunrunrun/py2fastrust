"""str.encode with the strict ASCII codec and its UnicodeEncodeError messages."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''print('ABC'.encode('ascii'), 'xyz'.encode(encoding='US-ASCII'), 'q'.encode('ascii', 'strict'))
for s in ['café!', 'aあいb', '\\U0001f600', 'ok']:
    try:
        print(s.encode('ascii'))
    except UnicodeEncodeError as e:
        print('UnicodeEncodeError', e)
try:
    'é'.encode('ascii')
except ValueError as e:
    print('ValueError', e)
'''


class AsciiEncode(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64',):
            with self.subTest(integer=integer):self.check(integer)

    def check(self, integer):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer, string_mode='unicode'))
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
