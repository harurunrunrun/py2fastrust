"""bisect/insort over source instances call their rich comparisons in CPython's probe order."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from bisect import insort_right, insort_left, bisect_left, bisect_right, insort, bisect
trace = []
class Entry:
    def __init__(self, score):
        self.score = score
    def __lt__(self, rhs):
        trace.append((self.score, rhs.score))
        return self.score < rhs.score
class Weird:
    def __init__(self, score):
        self.score = score
    def __lt__(self, rhs):
        return self.score - rhs.score if self.score < rhs.score else 0
data = [Entry(1), Entry(2)]
insort_right(data, Entry(1))
print([x.score for x in data])
print(trace)
trace.clear()
data = [Entry(i) for i in range(0, 20, 2)]
print(bisect_left(data, Entry(7)), bisect_right(data, Entry(8)), bisect(data, Entry(8), 2, 6), bisect_left(data, Entry(8), hi=-1))
insort_left(data, Entry(8)); insort(data, Entry(8), 0, 3)
print([x.score for x in data], len(trace))
w = [Weird(1), Weird(5)]
insort_right(w, Weird(3)); print([x.score for x in w])
try:
    bisect_left(data, Entry(1), -1)
except ValueError as e:
    print('ValueError', e)
try:
    bisect_right(data, Entry(1), 0, 100)
except IndexError as e:
    print('IndexError', e)
'''


class BisectSourceInstances(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64', 'bigint'):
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
