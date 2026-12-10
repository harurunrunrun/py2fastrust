"""Integer sample counts use the original draw order and bisect protocol."""
import unittest

from test_native_exception_handlers import compare


class RandomSampleCountTests(unittest.TestCase):
    def test_counts_with_shared_random_state(self):
        compare(self, '''from random import Random
state = Random(0)
print(state.sample(["red", "green", "blue"], 4, counts=[2, 0, 5]))
state.seed(a=17, version=2)
print(state.sample(("a", "b", "c"), 3, counts=(2, -1, 5)))
print(state.getrandbits(12))
''', '')

    def test_optional_counts_and_empty_populations(self):
        compare(self, '''import random
random.seed(2)
counts = [1, 2, 3] if int(input()) else None
print(random.sample(range(1, 7, 2), 2, counts=counts))
print(random.sample([], 0, counts=()))
''', '1\n')

    def test_invalid_counts_do_not_advance_the_stream(self):
        compare(self, '''from random import Random
state = Random(0)
for counts in ([2], [-3, 0], [0, 0]):
    try:
        state.sample([1,2], 1, counts=counts)
    except ValueError as error:
        print(error)
print(state.getrandbits(10))
''', '')
