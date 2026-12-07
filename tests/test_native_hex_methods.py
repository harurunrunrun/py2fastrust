"""float.hex, bytes.hex and bytearray.hex match CPython's text."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = "print((0.5).hex())\nfor x in [1.0, -2.75, 0.0, -0.0, 5e-324, 1e308, float('inf'), float('-inf'), float('nan'), 0.1, 3.0e-310]:\n    print(x.hex())\nprint(b'ab\\x00\\xff'.hex(), bytearray(b'z').hex(), b''.hex())\nscore = float(input())\nprint(score.hex(), (score * 3).hex())\n"


class HexMethods(unittest.TestCase):
    def test_i64(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input='0.7\n', capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input='0.7\n', capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
