"""Fixed tuples sliced with runtime bounds produce CPython's tuples and errors."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'p = (1, 2, 3, 4, 5)\nstep = int(input())\nprint(p[::step], p[1:step], p[-step:], p[::-step])\nmixed = (1, "a", 2.5)\nprint(mixed[step - 2:], (1, 2)[0:step])\nprint(p[1:3], p[::-1])\nfrom typing import NamedTuple\nclass Pair(NamedTuple):\n    x: int\n    y: int\npair = Pair(3, 4)\nprint(pair[step - 1:], pair[::-step])\ntry:\n    print(p[::step - 2])\nexcept ValueError as e:\n    print("ValueError", e)\n'


class RuntimeTupleSlices(unittest.TestCase):
    def test_steps(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            for data in ('2\n', '1\n', '-3\n'):
                expected = subprocess.run([sys.executable, '-c', PROGRAM], input=data, capture_output=True, text=True, timeout=60)
                actual = subprocess.run([str(directory / 'main')], input=data, capture_output=True, text=True, timeout=60)
                self.assertEqual(actual.stdout, expected.stdout, data)
        finally:
            shutil.rmtree(directory)


if __name__ == '__main__':
    unittest.main()
