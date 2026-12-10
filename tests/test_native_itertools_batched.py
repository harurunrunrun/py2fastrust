"""Batches are typed tuples produced lazily from the original cursor."""
import unittest

from test_native_exception_handlers import compare


class NativeBatchedTests(unittest.TestCase):
    def test_original_example_and_tuple_unpacking(self):
        compare(self, """from itertools import batched
print(list(batched(range(4), 2, strict=True)))
for a, b in batched(range(4), 2, strict=True):
    print(a, b)
print(list(batched([], 2)))
""", "")

    def test_dynamic_rank_and_shared_cursor(self):
        compare(self, """import itertools
batch = itertools.batched
original = iter([1, 2, 3, 4, 5, 6])
items = batch(n=int(input()), iterable=original)
print(next(items))
print(next(original))
print(list(items))
""", "2\n")

    def test_strict_short_batch_and_other_source_errors_are_terminal(self):
        compare(self, """from itertools import batched
one = batched(range(3), 2, strict=True)
print(next(one))
try:
    next(one)
except ValueError as error:
    print(str(error))
print(next(one, None))

two = batched(map(int, ['1', 'bad', '2', '3']), 2)
try:
    next(two)
except ValueError as error:
    print(str(error))
print(next(two, None))

source = iter([11])
too_wide = batched(source, 2**61)
try:
    next(too_wide)
except MemoryError:
    print('allocation failed before pull')
print(next(source))
""", "")

    def test_construction_validation_order_and_deferred_generator(self):
        compare(self, """from itertools import batched

class Strict:
    def __bool__(self):
        print('strict')
        return True

def item(x):
    print('pull', x)
    return x

try:
    batched(range(4), 'invalid', strict=Strict())
except TypeError as error:
    print(str(error))
try:
    batched(range(4), 0, strict=Strict())
except ValueError as error:
    print(str(error))
try:
    batched(range(4), 2, False)
except TypeError as error:
    print(str(error))

cursor = batched((item(x) for x in range(4)), 2, strict=Strict())
print('created')
print(next(cursor))
""", "")
