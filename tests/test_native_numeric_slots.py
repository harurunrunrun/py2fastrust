"""int/float/complex/abs/round and math.ceil/floor/trunc dispatch to source numeric hooks."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'class Score:\n    def __int__(self):\n        return 4\n\nprint(int(Score()))\n'),
    ('i64', '', 'class Score:\n    def __float__(self):\n        return 0.25\n\nprint(float(Score()))\n'),
    ('i64', '', 'class Score:\n    def __complex__(self):\n        return 4j\n\nprint(complex(Score()))\n'),
    ('i64', '', 'class Score:\n    def __abs__(self):\n        return 4\n\nprint(abs(Score()))\n'),
    ('i64', '', 'class Score:\n    def __round__(self,digits=None):\n        return 4\n\nprint(round(Score()))\n'),
    ('i64', '', 'from math import ceil\n\nclass Score:\n    def __ceil__(self):\n        return 4\n\nprint(ceil(Score()))\n'),
    ('i64', '', 'from math import floor\n\nclass Score:\n    def __floor__(self):\n        return 4\n\nprint(floor(Score()))\n'),
    ('i64', '', 'from math import trunc\n\nclass Score:\n    def __trunc__(self):\n        return 4\n\nprint(trunc(Score()))\n'),
    ('i64', '3\n', "import math\nclass Value:\n    def __init__(self, n):\n        self.n = n\n    def __int__(self):\n        return self.n * 2\n    def __float__(self):\n        return self.n / 4\n    def __abs__(self):\n        return Value(abs(self.n))\n    def __round__(self, digits=None):\n        return self.n if digits is None else (self.n, digits)\n    def __floor__(self):\n        return self.n - 1\n    def __ceil__(self):\n        return self.n + 1\n    def __trunc__(self):\n        return 0\nclass Bad:\n    def __int__(self):\n        return 'x'\n    def __float__(self):\n        return 1\nn = int(input())\nv = Value(-n)\nprint(int(v), float(v), abs(v).n, round(v), round(v, 2), math.floor(v), math.ceil(v), math.trunc(v))\ntry:\n    print(int(Bad()))\nexcept TypeError as error:\n    print(str(error))\ntry:\n    print(float(Bad()))\nexcept TypeError as error:\n    print(str(error))\n"),
    ('bigint', '5\n', "import math\nclass Value:\n    def __init__(self, n):\n        self.n = n\n    def __int__(self):\n        return self.n * 2\n    def __float__(self):\n        return self.n / 4\n    def __abs__(self):\n        return Value(abs(self.n))\n    def __round__(self, digits=None):\n        return self.n if digits is None else (self.n, digits)\n    def __floor__(self):\n        return self.n - 1\n    def __ceil__(self):\n        return self.n + 1\n    def __trunc__(self):\n        return 0\nclass Bad:\n    def __int__(self):\n        return 'x'\n    def __float__(self):\n        return 1\nn = int(input())\nv = Value(-n)\nprint(int(v), float(v), abs(v).n, round(v), round(v, 2), math.floor(v), math.ceil(v), math.trunc(v))\ntry:\n    print(int(Bad()))\nexcept TypeError as error:\n    print(str(error))\ntry:\n    print(float(Bad()))\nexcept TypeError as error:\n    print(str(error))\n"),
)


class NumericSlots(unittest.TestCase):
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
