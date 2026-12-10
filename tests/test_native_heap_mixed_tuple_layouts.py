"""Heap comparisons preserve Python tuple ordering across native layouts."""

import shutil
import unittest

from tests import test_native_heapq as heap_tests


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class HeapMixedTupleLayoutsTests(unittest.TestCase):
    compare = heap_tests.HeapExecutionTests.compare

    def test_ordinary_mixed_tuple_heap_and_short_prefixes(self):
        self.compare("""import heapq
n = int(input())
rank = tuple(range(n))
heap = [rank, (0, 3), (), (False, 1), (0, 1, 2, 3)]
heapq.heapify(heap)
print(heap)
while heap:
    print(heapq.heappop(heap))
""", ("0\n", "1\n", "2\n", "3\n", "5\n"))

    def test_framed_max_heap_with_nested_tuple_layouts(self):
        self.compare("""import heapq

def run():
    rank = tuple([(0,), (1,)])
    heap = [rank, ((0,),), ((0,), (2,)), ((0,), (1,), (2,))]
    try:
        heapq.heapify_max(heap)
    except TypeError as error:
        print(str(error))
    print(heap)
    print(heapq.heapreplace_max(heap, rank), heap)
    while heap:
        print(heapq.heappop_max(heap))

run()
""", modes=("i64", "bigint"))

    def test_fallible_fields_are_only_compared_when_reached(self):
        self.compare("""import heapq
rank = tuple(range(int(input())))
heap = [rank, (0, 'stop')]
try:
    heapq.heapify(heap)
    print(heapq.heappop(heap))
except TypeError as error:
    print(str(error))
print(heap)
""", ("0\n", "1\n", "2\n"), modes=("i64", "bigint"))


if __name__ == '__main__':
    unittest.main()
