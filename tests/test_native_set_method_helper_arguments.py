"""Set methods accept set arguments whose allocation comes from a helper's return value."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''def reach(i):
    return {i, i + 1}


coverage = [reach(i) for i in range(4)]
uncovered = set(range(4))
uncovered.difference_update(coverage[3])
print(len(uncovered), sorted(uncovered))
merged = set()
merged.update(reach(7))
merged.intersection_update(reach(8))
print(sorted(merged))
print(uncovered.issuperset(reach(0)), reach(5).isdisjoint(uncovered))
print(sorted(uncovered.union(coverage[2])), sorted(uncovered.difference(reach(1))))
'''


class SetMethodHelperArguments(unittest.TestCase):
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
