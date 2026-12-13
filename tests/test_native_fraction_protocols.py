"""Fraction values in bisection, tuple ordering, math conversions and sum (CPython 3.14)."""
import unittest

from test_native_exception_handlers import compare

SOURCE = '''from bisect import insort, bisect_left, bisect_right
from fractions import Fraction
from math import sqrt, floor, ceil, trunc, log, isfinite
a = [Fraction(1, 2)]
insort(a, Fraction(1, 3))
insort(a, Fraction(1, 2))
insort(a, Fraction(2, 1))
print(a[0].denominator, a, bisect_left(a, Fraction(1, 2)), bisect_right(a, Fraction(1, 2)))
rows = [(Fraction(1, 2), 1)]
insort(rows, (Fraction(1, 3), 2))
insort(rows, (Fraction(1, 2), 0))
print(rows, (Fraction(1, 2), 1) < (Fraction(1, 3), 2), (Fraction(1, 2), 1) == (Fraction(1, 2), 1))
print(sqrt(Fraction(9, 4)), log(Fraction(1, 8), 2))
for f in (Fraction(7, 2), Fraction(-7, 2), Fraction(4), Fraction(-1, 3)):
    print(floor(f), ceil(f), trunc(f), isfinite(f))
print(sum([Fraction(1, 2)]), sum([Fraction(1, 2), Fraction(1, 3), 2]), sum([1, Fraction(1, 4)], 3))
xs = [Fraction(k, k + 1) for k in range(4)]
print(sum(xs), sum(x * x for x in xs), sum([]) + 0)
'''


class NativeFractionProtocolTests(unittest.TestCase):
    def test_bisection_ordering_math_and_sum(self):
        compare(self, SOURCE, '', integers=('i64', 'bigint'))


if __name__ == '__main__':
    unittest.main()
