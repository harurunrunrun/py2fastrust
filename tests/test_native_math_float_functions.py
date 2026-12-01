"""Floating math functions call the platform libm with CPython's domain and
range checks; values and errors match CPython on both paths."""
import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
import test_native_mapping_mutations as execution


CASES = ["import math\nvalues = [0.0, -0.0, 0.5, -0.75, 1.0, 2.5, -3.0, 700.0, 710.0, float('inf'), float('-inf'), float('nan'), 3, True]\nnames = ['exp', 'exp2', 'expm1', 'sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'sinh', 'cosh', 'tanh',\n         'asinh', 'acosh', 'atanh', 'log1p', 'fabs', 'cbrt', 'degrees', 'radians', 'erf', 'erfc']\nfor v in values:\n    row = []\n    row.append(repr(math.exp(v)) if v < 700 else 'skip')\n    print(v, row)\nprint(math.exp(1.5), math.sin(1), math.cos(2), math.tan(0.5), math.atan(3), math.asin(0.5), math.acos(-0.25))\nprint(math.sinh(2), math.cosh(2), math.tanh(0.3), math.asinh(1), math.acosh(2), math.atanh(0.5))\nprint(math.log1p(1e-10), math.fabs(-2), math.degrees(1), math.radians(180), math.erf(1), math.erfc(1))\nprint(math.exp2(10), math.expm1(1e-5), math.atan2(1, -1), math.copysign(3, -0.0), math.fmod(-7, 3), math.pow(2, 0.5))\nprint(math.pow(2, 10), math.fmod(5, float('inf')), math.pow(float('nan'), 0), math.exp(float('-inf')))\nt = 12.5\nc, v = 100, 103\nprint(math.exp((c - v) / t), 3 < math.exp(2))\n", 'import math\nprint(1)\nprint(math.exp(1000))\n', "import math\nprint(1)\nprint(math.sin(float('inf')))\n", 'import math\nprint(1)\nprint(math.asin(2))\n', 'import math\nprint(1)\nprint(math.acosh(0))\n', 'import math\nprint(1)\nprint(math.atanh(1))\n', 'import math\nprint(1)\nprint(math.log1p(-1))\n', 'import math\nprint(1)\nprint(math.pow(0, -1))\n', 'import math\nprint(1)\nprint(math.pow(10, 400))\n', 'import math\nprint(1)\nprint(math.pow(-8, 1/3))\n', 'import math\nprint(1)\nprint(math.fmod(5, 0))\n', 'import math\nprint(1)\nprint(math.cosh(1000))\n', "import math\nprint(1)\nprint(math.exp('a'))\n", 'import math\nprint(1)\nprint(math.exp(1, 2))\n', 'import math\nprint(1)\nprint(math.atan2(1))\n', 'import math\nclass Annealer:\n    def __init__(self, t):\n        self.t = t\n    def accept(self, cost, value):\n        return value <= cost or 0.5 < math.exp((cost - value) / self.t)\na = Annealer(12.5)\nprint(a.accept(100, 103), a.accept(100, 140), math.exp(-0.24))\n']


class MathFloatFunctionSelection(unittest.TestCase):
    def test_programs_convert(self):
        for source in CASES:
            for integer in ('i64', 'i128', 'bigint'):
                with self.subTest(source=source.splitlines()[-1], integer=integer):
                    result = transpile(source, TranspileOptions(integer=integer, license='none', arithmetic='python'))
                    self.assertTrue(result.success, result.diagnostics)

    def test_cbrt_stays_unsupported(self):
        result = transpile('import math\nprint(math.cbrt(27))\n', TranspileOptions(license='none'))
        self.assertFalse(result.success)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class MathFloatFunctionExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in CASES:
            with self.subTest(source=source.splitlines()[-1]):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
