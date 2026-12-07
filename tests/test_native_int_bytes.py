"""int.to_bytes and int.from_bytes match CPython's bytes, defaults and errors."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'print((257).to_bytes(2, \'little\'))\nprint(int.from_bytes(b\'\\x01\\x01\', \'little\'))\nmask = (1 << 20) | 5\npacked = mask.to_bytes(4, byteorder=\'big\')\nprint(packed, int.from_bytes(packed), int.from_bytes(packed, \'big\'))\nprint((-2).to_bytes(2, \'big\', signed=True), int.from_bytes(b\'\\xff\\xfe\', \'big\', signed=True))\nprint((255).to_bytes(), (0).to_bytes(0, \'little\'), int.from_bytes(b\'\', \'little\'))\ndef check(n, length, order):\n    try:\n        print(n.to_bytes(length, order))\n    except OverflowError as e:\n        print("OverflowError", e)\n    except ValueError as e:\n        print("ValueError", e)\ncheck(256, 1, \'big\')\ncheck(-1, 2, \'big\')\ncheck(1, -1, \'big\')\ncheck(1, 1, \'middle\')\ncheck(-129, 1, \'little\')\n'


class IntBytes(unittest.TestCase):
    def test_integer_modes(self):
        expected = subprocess.run([sys.executable, '-c', PROGRAM], capture_output=True, text=True, timeout=60)
        for integer in ('i64', 'i128', 'bigint'):
            with self.subTest(integer=integer):
                result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
