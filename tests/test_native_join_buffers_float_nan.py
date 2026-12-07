"""bytes.join accepts buffer items and float arrays quiet signaling NaNs like C conversions."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from array import array
scores = array('f', b'\\x01\\x00\\x80\\x7f')
scores[0] = scores[0]
print(scores.tobytes())
s2 = array('f', b'\\x01\\x00\\x80\\xff\\x00\\x00\\xc0\\x7f')
print(str(s2[0]), str(s2[1]))
s2.append(s2[0])
s2.append(s2.pop(1))
print(s2.tobytes())
print(b'!'.join([bytearray(b'A'), b'B']), b'-'.join([array('H', [65]), array('B', [66, 67])]))
try:
    '!'.join(['a', bytearray(b'b')])
except TypeError as e:
    print(e)
'''


class JoinBuffersFloatNan(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64',):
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
