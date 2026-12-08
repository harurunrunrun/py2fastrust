"""callable() decided from static carriers: functions, class objects, __call__ instances and unions."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'def score(n):return n\nprint(callable(score),callable(7))\n'),
    ('i64', '1\n', "class Move:\n    def __init__(self): self.cost = 7\nclass Runner(Move):\n    def __call__(self, x): return x + self.cost\nclass Sub(Runner):\n    pass\nn = int(input())\nvalues = [1, 'a', None, [n], (n,), {n: 1}, {n}, 2.5]\nprint([callable(v) for v in values])\nprint(callable(Move()), callable(Runner()), callable(Sub()), callable(Move), callable(len), callable(print))\nf = score = lambda v: v * 2\nprint(callable(f), callable(f(n)), callable(ValueError), callable(ValueError('x')))\npick = Move() if n else Runner()\nprint(callable(pick), callable(iter(values)), callable(range(n)), callable(b'x'))\n"),
    ('i64', '0\n', "class Move:\n    def __init__(self): self.cost = 7\nclass Runner(Move):\n    def __call__(self, x): return x + self.cost\nclass Sub(Runner):\n    pass\nn = int(input())\nvalues = [1, 'a', None, [n], (n,), {n: 1}, {n}, 2.5]\nprint([callable(v) for v in values])\nprint(callable(Move()), callable(Runner()), callable(Sub()), callable(Move), callable(len), callable(print))\nf = score = lambda v: v * 2\nprint(callable(f), callable(f(n)), callable(ValueError), callable(ValueError('x')))\npick = Move() if n else Runner()\nprint(callable(pick), callable(iter(values)), callable(range(n)), callable(b'x'))\n"),
)


class BuiltinCallable(unittest.TestCase):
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
