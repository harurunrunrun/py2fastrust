"""operator.neg/pos/invert/inv as callables over builtin numbers and source unary methods."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '7\n', "from operator import neg, pos, invert, inv\nprint(list(map(neg,(-2, 0, 5))))\nn = int(input())\nprint(neg(n), pos(True), invert(n), inv(-n), neg(-0.0), neg(2.5), pos(-1.5))\ntry:\n    invert(1.5)\nexcept TypeError as error:\n    print(error)\ntry:\n    neg('x')\nexcept TypeError as error:\n    print(error)\n"),
    ('bigint', '-3\n', "from operator import neg, pos, invert, inv\nprint(list(map(neg,(-2, 0, 5))))\nn = int(input())\nprint(neg(n), pos(True), invert(n), inv(-n), neg(-0.0), neg(2.5), pos(-1.5))\ntry:\n    invert(1.5)\nexcept TypeError as error:\n    print(error)\ntry:\n    neg('x')\nexcept TypeError as error:\n    print(error)\n"),
    ('i64', '', 'from operator import neg\nprint(list(map(neg,(-2, 0, 5))))\n'),
    ('i64', '', "from operator import neg\nclass Vector:\n    def __init__(self, x):\n        self.x = x\n    def __neg__(self):\n        print('neg', self.x)\n        return Vector(-self.x)\nprint(neg(Vector(3)).x)\n"),
)


class OperatorUnary(unittest.TestCase):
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
