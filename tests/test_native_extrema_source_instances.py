"""min/max over source instances dispatch item < best (item > best) to rich comparisons."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''trace = []
class Entry:
    def __init__(self, score):
        self.score = score
    def __lt__(self, other):
        trace.append(('lt', self.score, other.score))
        return self.score < other.score
    def __gt__(self, other):
        trace.append(('gt', self.score, other.score))
        return self.score > other.score
print(min([Entry(2), Entry(1)]).score)
xs = [Entry(v) for v in (5, 3, 8, 3, 9, 1)]
print(min(xs).score, max(xs).score, min(Entry(4), Entry(4)).score, max(xs, key=lambda e: -e.score).score)
print(min([], default=Entry(7)).score)
print(trace)
class Half:
    def __init__(self, v):
        self.v = v
    def __lt__(self, other):
        return self.v < other.v
print(max(Half(1), Half(2)).v)
'''


class ExtremaSourceInstances(unittest.TestCase):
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
