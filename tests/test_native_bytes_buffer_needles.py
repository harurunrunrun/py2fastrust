"""bytes searches and prefix checks accept bytearray and array buffer needles."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "print(b'BANANA'.find(bytearray(b'AN')))\n"),
    ('i64', '', "from array import array\nprint(b'BANANA'.find(array('B', [65,78])))\n"),
    ('i64', '', "print(b'BANANA'.startswith(bytearray(b'BA')))\n"),
    ('i64', '2\n', "from array import array\nn = int(input())\ndata = b'BANANA' * n\nprint(data.find(bytearray(b'AN')), data.rfind(bytearray(b'NA')), data.count(bytearray(b'A')), data.index(array('B', [65, 78])))\nprint(data.startswith(bytearray(b'BA')), data.endswith((bytearray(b'XX'), b'NA')), b'\\x01\\x00\\x00\\x00'.find(array('i', [1])))\ntry:\n    print(data.index(bytearray(b'Q')))\nexcept ValueError as error:\n    print(str(error))\n"),
    ('bigint', '1\n', "from array import array\nn = int(input())\ndata = b'BANANA' * n\nprint(data.find(bytearray(b'AN')), data.rfind(bytearray(b'NA')), data.count(bytearray(b'A')), data.index(array('B', [65, 78])))\nprint(data.startswith(bytearray(b'BA')), data.endswith((bytearray(b'XX'), b'NA')), b'\\x01\\x00\\x00\\x00'.find(array('i', [1])))\ntry:\n    print(data.index(bytearray(b'Q')))\nexcept ValueError as error:\n    print(str(error))\n"),
)


class BytesBufferNeedles(unittest.TestCase):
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
