"""bytes.decode with literal UTF-8 encodings, keyword binding and the strict, replace and ignore handlers."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', 'ascii', 'print(b"route".decode("utf-8", "strict"))\nprint(b"route".decode(encoding="utf-8", errors="strict"))\nprint(bytes(bytearray([255])).decode(\'utf-8\', \'replace\'))\nprint(bytes(bytearray([65,255,66])).decode(\'utf-8\', \'ignore\'))\n'),
    ('bigint', 'unicode', 'print(b"route".decode("utf-8", "strict"))\nprint(b"route".decode(encoding="utf-8", errors="strict"))\nprint(bytes(bytearray([255])).decode(\'utf-8\', \'replace\'))\nprint(bytes(bytearray([65,255,66])).decode(\'utf-8\', \'ignore\'))\ndata = bytes(bytearray([0xe3, 0x81, 0x41, 0xf0, 0x9f, 0x99, 0x82, 0xc3, 0xed, 0xa0, 0x80, 0x42]))\nprint(ascii(data.decode(\'UTF8\', errors=\'replace\')), ascii(data.decode(errors=\'ignore\')))\ntry:\n    data.decode(\'utf-8\', \'strict\')\nexcept UnicodeDecodeError as error:\n    print(error)\n'),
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
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
