"""heapq.merge retains its inputs and advances only their current heads."""
import unittest

from test_native_exception_handlers import compare


class HeapMergeTests(unittest.TestCase):
    def test_heap_order_stable_ties_and_reverse(self):
        compare(self, '''from heapq import merge

print(list(merge([1, 3], range(2, 6, 2), (), [7], key=None)))
print(list(merge([True, 2], [1, 3], [1, 4])))
print(list(merge([4, True], [3, 1], [2, 1], reverse=True)))
print(list(merge([('a', 1), ('c', 0)], [('b', 4), ('c', 1)])))
print(list(merge()), list(merge([])), list(merge([], [])))
''', '')

    def test_sources_stay_lazy_and_observe_container_mutation(self):
        compare(self, '''import heapq

def left(value):
    print('left', value)
    return value

def right(value):
    print('right', value)
    return value

rows = [1, 3]
saved = heapq.merge
source = saved(map(left, rows), map(right, [2, 4]))
alias = source
print('created', iter(alias) is source)
rows.append(5)
for value in source:
    print('first', value)
    break
print('paused')
rows.append(7)
print('second', next(alias))
print('tail', list(source), list(alias))
''', '')

    def test_nested_merge_and_lazy_source_errors(self):
        compare(self, '''from heapq import merge

def mark(value):
    print('pull', value)
    if value == 3:
        raise ValueError('failed pull')
    return value

print(list(merge(merge([1], [4]), [2], [3])))
stream = merge(map(mark, [1, 3, 5]), [2, 4])
print('created')
print(next(stream))
try:
    next(stream)
except ValueError as error:
    print(str(error))
print(next(stream, 0))

invalid = merge(map(mark, [1]), 7)
print('constructed invalid')
try:
    next(invalid)
except TypeError as error:
    print(str(error))
print(next(invalid, 0))
''', '')
