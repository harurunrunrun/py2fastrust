"""itertools.groupby keeps its input iterator after a failed or StopIteration-ended pull."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAMS = ('from itertools import groupby\n\ndef value(n):\n    if n == 2:\n        raise StopIteration("skip")\n    return n\n\ngroups = groupby(map(value, [1, 2, 3]))\n_, first = next(groups)\nprint(list(first))\nprint([key for key, _ in groups])\n',
            'from itertools import groupby\n\ndef value(n):\n    if n == 2:\n        raise ValueError("skip")\n    return n\n\ngroups = groupby(map(value, [1, 2, 3]))\n_, first = next(groups)\nprint(next(first))\ntry:\n    print(next(first))\nexcept ValueError as error:\n    print(str(error))\nprint([key for key, _ in groups])\n')


class GroupbyResumedSource(unittest.TestCase):
    def test_modes(self):
        for index, program in enumerate(PROGRAMS):
            with self.subTest(index=index):self.check('i64', program)

    def check(self, integer, PROGRAM):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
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
