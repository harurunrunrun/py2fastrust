"""Indexes that do not fit Py_ssize_t raise CPython's index-size IndexError."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'try:\n    print([1][2**130])\nexcept IndexError as exc:\n    print(str(exc))\ntry:\n    print([1][-2**130])\nexcept IndexError as exc:\n    print(str(exc))\nx = [1, 2]\ntry:\n    x[2**64] = 5\nexcept IndexError as exc:\n    print(str(exc))\ntry:\n    print((1, 2)[2**70], "ab"[2**70])\nexcept IndexError as exc:\n    print(str(exc))\ny = [5, 6, 7]\nprint(y[-1], y[2], "abc"[-3])\ntry:\n    print("abc"[2**80])\nexcept IndexError as exc:\n    print(str(exc))\ntry:\n    print(b"ab"[-2**80])\nexcept IndexError as exc:\n    print(str(exc))\n'


class IndexSizeErrors(unittest.TestCase):
    def test_bigint(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='bigint'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], capture_output=True, text=True, timeout=60)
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
