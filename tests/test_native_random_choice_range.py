"""Random range selection preserves CPython's draw and error order."""
import unittest

from test_native_exception_handlers import compare


class RandomChoiceRangeTests(unittest.TestCase):
    def test_ranges_and_late_failure_preserve_random_state(self):
        compare(self, '''import random

rng = random.Random(-15283)
print(rng.choice(range(5)), rng.choice(range(10, -11, -3)))
try:
    rng.choice(range(4, 0))
except IndexError as error:
    print(error)
try:
    rng.choice(range(-9223372036854775807, 9223372036854775807))
except OverflowError as error:
    print(error)
print(rng.choice(range(99, 100)))
print(rng.randrange(100))
random.seed(8)
print(random.choice(range(-10, 10, 3)))
''', '')

    def test_range_distance_and_step_use_unsigned_magnitude(self):
        compare(self, '''import random

rng = random.Random(91)
minimum = -170141183460469231731687303715884105727 - 1
maximum = 170141183460469231731687303715884105727
try:
    rng.choice(range(minimum, maximum))
except OverflowError as error:
    print(error)
print(rng.choice(range(maximum, minimum, minimum)))
print(rng.choice(range(minimum, maximum, maximum)))
print(rng.randrange(100))
''', '', integers=('i128', 'bigint'))
