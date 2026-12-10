"""Literal UTF-8 and ASCII decoding for immutable and mutable byte buffers."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


MUTABLE_AND_ASCII = r"""print(bytearray(b'..#').decode())
print(b'QRST'.decode('ascii'))
data = bytearray(b'grid')
old = data.decode(encoding='US-ASCII', errors='strict')
data[0] = 71
print(old, data.decode('646'))
try:
    print(b'A\xc3\xa9'.decode('us-ascii'))
except UnicodeDecodeError as error:
    print(str(error))
data.append(255)
try:
    print(data.decode())
except UnicodeDecodeError as error:
    print(str(error))
"""


CASES = (
    ('i64', 'ascii', 'print(b"route".decode("utf-8", "strict"))\nprint(b"route".decode(encoding="utf-8", errors="strict"))\nprint(bytes(bytearray([255])).decode(\'utf-8\', \'replace\'))\nprint(bytes(bytearray([65,255,66])).decode(\'utf-8\', \'ignore\'))\n'),
    ('bigint', 'unicode', 'print(b"route".decode("utf-8", "strict"))\nprint(b"route".decode(encoding="utf-8", errors="strict"))\nprint(bytes(bytearray([255])).decode(\'utf-8\', \'replace\'))\nprint(bytes(bytearray([65,255,66])).decode(\'utf-8\', \'ignore\'))\ndata = bytes(bytearray([0xe3, 0x81, 0x41, 0xf0, 0x9f, 0x99, 0x82, 0xc3, 0xed, 0xa0, 0x80, 0x42]))\nprint(ascii(data.decode(\'UTF8\', errors=\'replace\')), ascii(data.decode(errors=\'ignore\')))\ntry:\n    data.decode(\'utf-8\', \'strict\')\nexcept UnicodeDecodeError as error:\n    print(error)\n'),
    ('i64', 'ascii', MUTABLE_AND_ASCII),
    ('bigint', 'ascii', MUTABLE_AND_ASCII),
)


class BytesDecodeErrors(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, mode, source) in enumerate(CASES):
            stdin = ''
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer, string_mode=mode))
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
                self.assertEqual(actual.returncode, expected.returncode, actual.stderr)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
