"""In-place list repetition keeps the list object and repeats its items."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'def select(items, limit):\n    keep = []\n    for item in items:\n        keep.append(item)\n        if len(keep) >= limit:\n            keep *= 2\n    return keep\n\nprint(select([1, 2, 3], 3))\nrow = [0, 1]\nalias = row\nrow *= int(input())\nprint(row, alias is row)\nempty = [5]\nempty *= 0\nprint(empty)\n'


class InplaceListRepetition(unittest.TestCase):
    def test_i64(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input='3\n', capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input='3\n', capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
