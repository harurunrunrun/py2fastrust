"""Angle conversion scales floats without libm domain checks."""
import unittest

from test_native_exception_handlers import compare


class MathAngleTests(unittest.TestCase):
    def test_overflow_and_nonfinite_values(self):
        compare(self, '''from math import degrees, radians
import math

for value in [1e308, -1e308, float('inf'), float('-inf'), float('nan'), 0.0, -0.0]:
    print(math.degrees(value), degrees(value), radians(value))
''', '')

    def test_compiled_scalar_calls_use_the_same_scale(self):
        compare(self, '''import math

value = float(input())
print(math.degrees(value), math.radians(value))
''', '1.79e308\n')
