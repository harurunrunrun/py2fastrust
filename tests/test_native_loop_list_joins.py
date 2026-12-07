"""Conditionally rebound owned lists inside loops build and keep Python values."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'for value in [1, -1, -1]:\n    if value > 0:\n        snapshot = [value]\nprint(0)\nbest = None\nfor value in [3, -1, 5, -2]:\n    if value > 0:\n        best = [value, value * 2]\nprint(best)\ndef f(xs):\n    keep = None\n    for x in xs:\n        if x % 2:\n            keep = [x]\n    return keep\nprint(f([1, 2, 4]), f([2]))\n'


class LoopListJoins(unittest.TestCase):
    def test_i64(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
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
