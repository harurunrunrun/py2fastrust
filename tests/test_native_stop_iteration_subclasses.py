"""StopIteration subclasses (handlers, source __next__ exhaustion) and next() on instances that define __next__."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


MOVES = 'class Moves:\n    def __init__(self, n):\n        self.n = n\n    def __iter__(self):\n        return self\n    def __next__(self):\n        if self.n == 0:\n            raise STOP\n        self.n -= 1\n        return self.n\n\n'

CASES = (
    ('i64', '', "class NoMoves(StopIteration):\n    pass\n\ntry:\n    raise NoMoves('search exhausted')\nexcept StopIteration:\n    print('done')\n"),
    ('i64', '3\n', 'class NoMoves(StopIteration):\n    pass\n\n' + MOVES.replace('STOP', "NoMoves('out')")
                    + "for m in Moves(int(input())):\n    print(m)\nprint(next(Moves(0), 'default'), list(Moves(2)), next(Moves(2)))\n"
                    + "try:\n    next(Moves(0))\nexcept NoMoves as error:\n    print('NoMoves', error)\n"),
    ('bigint', '2\n', MOVES.replace('STOP', 'StopIteration') + "it = Moves(int(input()))\nprint(next(it), next(it, 9), next(it, 9), next(it, None))\n"
                       + "try:\n    next(Moves(0))\nexcept StopIteration:\n    print('stopped')\n"),
)


class StopIterationSubclasses(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
