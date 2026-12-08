"""bytes split/rsplit separators and strip characters accept bytearray and array buffers."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from array import array\nprint(b"A:B:C".split(bytearray(b":"),1))\nprint(b"A:B:C".rsplit(array("B",[58]),1))\nprint(b"A::C:".strip(bytearray(b"A:")))\nprint(b"A::C:".rstrip(array("B",[65,58])), b"::A".lstrip(bytearray(b":")))\nwords = b"x,y,,z".split(bytearray(b","))\nprint(words, len(words))\n'),
    ('bigint', '', 'from array import array\nprint(b"A:B:C".split(bytearray(b":"),1))\nprint(b"A:B:C".rsplit(array("B",[58]),1))\nprint(b"A::C:".strip(bytearray(b"A:")))\nprint(b"A::C:".rstrip(array("B",[65,58])), b"::A".lstrip(bytearray(b":")))\nwords = b"x,y,,z".split(bytearray(b","))\nprint(words, len(words))\n'),
)


class BytesBufferArguments(unittest.TestCase):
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
