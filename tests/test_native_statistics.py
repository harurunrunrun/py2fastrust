"""Native statistics lookup, iterator consumption and key identity."""
import shutil
import unittest

from test_native_exception_handlers import compare


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class StatisticsTests(unittest.TestCase):
    def test_median_low_uses_original_sorted_values(self):
        compare(self, '''import statistics as stats
from statistics import median_low as lower
first = [1]
second = [2]
third = [2]
fourth = [3]
result = stats.median_low([third, fourth, first, second])
print(result is third, result is second)
result.append(5)
print(first, second, third, fourth)
values = iter([3, 1, 7, 5])
print(lower(data=values), list(values))
print(lower(x * x for x in range(4)))
''', '')

    def test_median_low_empty_and_argument_binding(self):
        compare(self, '''from statistics import median_low
try:
    print(median_low([]))
except ValueError as error:
    print(str(error))
try:
    print(median_low(unexpected=3))
except TypeError as error:
    print(str(error))
''', '')
