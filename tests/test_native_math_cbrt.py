"""Cube-root rounding follows the platform math library used by CPython."""
import unittest

from test_native_exception_handlers import compare


class MathCubeRootTests(unittest.TestCase):
    def test_direct_and_captured_calls(self):
        compare(self, '''from math import cbrt
import math

print(math.cbrt(27.0))
root = cbrt
for value in [27.0, -27.0, 1.0, -1.0, 0.0, -0.0, 5e-324, 1e308,
              float('inf'), float('-inf'), float('nan')]:
    print(root(value).hex())
print(root(True), root(8))
''', '')
