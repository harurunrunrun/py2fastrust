"""copy.deepcopy keeps tuple identity and memoizes repeated tuples like CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


IMMUTABLE = 'from copy import deepcopy\n\nroute = tuple(map(int, input().split()))\nprint(deepcopy(route) is route, deepcopy(route) == route)\n'

SHARED = 'from copy import deepcopy\n\nn = int(input())\nrow = [2]\nroute = tuple([row] * n)\nstate = [route, route]\nbackup = deepcopy(state)\nprint(backup[0] is backup[1], backup[0] is route)\nbackup[0][0].append(3)\nprint(backup, state)\n'


class DeepcopyTuples(unittest.TestCase):
    def check(self, program, inputs):
        result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            for data in inputs:
                expected = subprocess.run([sys.executable, '-c', program], input=data, capture_output=True, text=True, timeout=60)
                actual = subprocess.run([str(directory / 'main')], input=data, capture_output=True, text=True, timeout=60)
                self.assertEqual((actual.stdout, actual.returncode), (expected.stdout, expected.returncode), data)
        finally:
            shutil.rmtree(directory)

    def test_immutable_tuple_is_returned(self):
        self.check(IMMUTABLE, ('3 4\n', '\n'))

    def test_repeated_tuples_stay_shared(self):
        self.check(SHARED, ('3\n', '1\n'))


if __name__ == '__main__':
    unittest.main()
