"""bytes() from lists and tuples of integers, with CPython's range error."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'print(bytes([65, 66, 67]))\ncells = [int(x) for x in input().split()]\nprint(bytes(cells), bytes((72, 105)), bytes([]), bytes(tuple(cells)))\ntry:\n    print(bytes([1, 256]))\nexcept ValueError as e:\n    print("ValueError", e)\ntry:\n    print(bytes([-1]))\nexcept ValueError as e:\n    print("ValueError", e)\n'


class BytesFromIntegers(unittest.TestCase):
    def test_modes(self):
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input='97 98\n', capture_output=True, text=True, timeout=60)
        for integer in ('i64', 'bigint'):
            with self.subTest(integer=integer):
                result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input='97 98\n', capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
