"""bytes.decode reports CPython's UTF-8 error byte range and reason."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'for data in ([255], [65, 226, 130], [0xe2, 0x28, 0xa1], [0xf0, 0x90, 0x28], [0xed, 0xa0, 0x80], [0xc0, 0x80], [65, 0xf0, 0x90, 0x80], [0xf4, 0x90], [104, 105]):\n    try:\n        print(bytes(bytearray(data)).decode())\n    except UnicodeDecodeError as e:\n        print(str(e))\n'),
    ('i64', '', 'try:\n    print(bytes(bytearray([255])).decode())\nexcept UnicodeDecodeError as e:\n    print(str(e))\n'),
    ('bigint', '', 'for data in ([255], [65, 226, 130], [0xe2, 0x28, 0xa1], [0xf0, 0x90, 0x28], [0xed, 0xa0, 0x80], [0xc0, 0x80], [65, 0xf0, 0x90, 0x80], [0xf4, 0x90], [104, 105]):\n    try:\n        print(bytes(bytearray(data)).decode())\n    except UnicodeDecodeError as e:\n        print(str(e))\n'),
)


class Utf8DecodeErrors(unittest.TestCase):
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
