"""array buffers: frombytes accepts itemsize-1 buffers and bytearray compares raw bytes with arrays."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from array import array
a = array('I')
a.frombytes(array('B', [1, 2, 3, 4]))
a.frombytes(bytearray(b'\\x05\\x00\\x00\\x00'))
print(a.tolist())
b = array('B', [7])
try:
    b.frombytes(b)
except BufferError as e:
    print('BufferError', e)
c = array('B')
c.frombytes(c)
print(c.tolist(), b.tolist())
try:
    array('I').frombytes(array('I', [1]))
except TypeError as e:
    print('TypeError', e)
try:
    array('I').frombytes(b'abc')
except ValueError as e:
    print('ValueError', e)
for use in [True, False]:
    src = bytearray(b'\\x01\\x02') if use else b'\\x03\\x04'
    d = array('H')
    d.frombytes(src)
    print(d.tolist())
print(bytearray(b'A') == array('B', [65]))
a = bytearray(b'A')
b = array('B', [65])
print(a == b, a != b, b == a, b != a)
print(bytearray(b'AB') < array('B', [65, 67]), array('B', [66]) > bytearray(b'A'))
print(bytearray(b'A\\x00\\x00\\x00') == array('I', [65]), bytearray(b'A') == array('I', [65]))
print(bytearray(b'\\x00\\x00\\x80?') == array('f', [1.0]), bytearray(b'\\xff') == array('b', [-1]))
'''


class ArrayBuffers(unittest.TestCase):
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
