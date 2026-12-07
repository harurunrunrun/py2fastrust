"""heapq.nsmallest/nlargest consult a source iterable's __len__ like heapq.py does."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from heapq import nsmallest, nlargest
log = []
class Queue:
    def __init__(self, jobs, mode):
        self.jobs = jobs
        self.mode = mode
    def __iter__(self):
        log.append('iter')
        return iter(self.jobs)
    def __len__(self):
        log.append('len')
        if self.mode == 1:
            raise TypeError('no length')
        self.jobs.append(0)
        return len(self.jobs)
class Plain:
    def __init__(self, jobs):
        self.jobs = jobs
    def __iter__(self):
        log.append('plain')
        return iter(self.jobs)
print(nsmallest(2, Queue([4, 1], 0)), nsmallest(1, Queue([4, 1], 0)), nsmallest(5, Queue([4, 1, 7], 0)))
print(nlargest(2, Queue([4, 1, 8], 1)), nlargest(0, Queue([3], 0)), nsmallest(2, Plain([5, 3, 9])))
print(nlargest(2, Queue([4, 1, 8], 0), key=lambda x: -x))
print(log)
'''


class HeapSelectionSourceLength(unittest.TestCase):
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
