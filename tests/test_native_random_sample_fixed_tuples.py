"""Fixed tuple populations share Random.sample's original selection indices."""

import shutil
import unittest

from tests import test_native_union_ordering as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class RandomSampleFixedTuplesTests(unittest.TestCase):
    setUpClass = classmethod(execution.NativeUnionOrderingTests.setUpClass.__func__)
    tearDownClass = classmethod(execution.NativeUnionOrderingTests.tearDownClass.__func__)
    compile = execution.NativeUnionOrderingTests.compile
    exercise = execution.NativeUnionOrderingTests.exercise

    def test_fixed_tuple_selection_and_stream_on_module_and_instance(self):
        self.exercise("""from random import Random, sample, seed, getrandbits
rng = Random(1)
rank = (5, 7)
print(rng.sample((5, 7), 1), rng.sample(rank, 2))
print(rng.sample((0, 'seven', True, (1, 2)), 4))
print(rng.sample((), 0), rng.sample(rank, False), rng.sample(rank, True))
print(rng.getrandbits(32))
seed(48)
print(sample(population=rank, k=2, counts=None), getrandbits(32))
""", ("",), modes=("i64", "bigint"))

    def test_selected_fields_retain_mutable_aliases(self):
        self.exercise("""from random import Random
rng = Random(2)
item = [4]
pool = (item, item)
selected = rng.sample(pool, 2)
selected[0].append(5)
print(pool, selected, selected[1] is item)
selected[0] = [6]
print(pool, selected, selected[1] is item)
""", ("",), modes=("i64", "bigint"))

    def test_length_and_type_checks_precede_random_draws(self):
        self.exercise("""from random import Random
flag = int(input())
rng = Random(100)
reference = Random(100)
pop = (5, 7) if flag else None
size = 1.0 if flag == 1 else 3.0 if flag == 2 else None
try:
    rng.sample(pop, size)
except (ValueError, TypeError) as error:
    print(str(error))
try:
    rng.sample((5, 7), -1)
except ValueError as error:
    print(str(error))
try:
    rng.sample((5, 7), 1, None)
except TypeError as error:
    print(str(error))
print(rng.getrandbits(32), reference.getrandbits(32))
""", ("0\n", "1\n", "2\n", "3\n"), modes=("i64", "bigint"))


if __name__ == '__main__':
    unittest.main()
