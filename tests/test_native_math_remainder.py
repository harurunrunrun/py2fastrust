"""Differential checks for the CPython IEEE remainder primitive."""
import shutil
import unittest

from test_native_exception_handlers import compare

NORMAL = """
import math
from math import remainder as rem
large = 1.7976931348623157e308
tiny = 5e-324
print(math.remainder(7.0, 4.0))
for x in [0.0, -0.0, 2.0, 6.0, 10.0, 14.0, -6.0, -10.0, -12.0, large, -large,
          tiny, 3*tiny, 5*tiny, -3*tiny, 1e300, 3, True]:
    for y in [4.0, -4.0, large, 2*tiny, 3*tiny, float('inf'), float('-inf')]:
        print(rem(x, y).hex())
"""

ERRORS = """
from math import remainder
inf = float('inf')
nan = float('nan')
for x,y in [(1., 0.), (-1., -0.), (inf, 2.), (-inf, -inf), (0., inf)]:
    try:
        print(remainder(x, y))
    except ValueError as error:
        print(str(error))
for x,y in [(nan, 0.), (inf, nan), (nan, -nan), (1., -nan)]:
    print(remainder(x, y))
try:
    remainder('bad', 0)
except TypeError as error:
    print(str(error))
try:
    remainder(1, 2, 3)
except TypeError as error:
    print(str(error))
try:
    remainder(1, y=2)
except TypeError as error:
    print(str(error))
"""

BIGINT = """
from math import remainder
n = 10 ** 400
for x, y in [(n, 0.0), (float('nan'), n)]:
    try:
        print(remainder(x, y))
    except OverflowError as error:
        print(str(error))
print(remainder(2**123, 2**120+1))
"""


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class MathRemainderTests(unittest.TestCase):
    def test_finite_subnormal_and_signed_zero_cases(self):
        compare(self, NORMAL, '')

    def test_special_values_and_exact_error_messages(self):
        compare(self, ERRORS, '')

    def test_bigint_argument_conversion_precedes_numeric_specials(self):
        compare(self, BIGINT, '', integers=('bigint',))
