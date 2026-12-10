"""Heap selection observes shortcut comparisons before converting counts."""
import unittest

from test_native_exception_handlers import compare


class HeapNonintegerCountTests(unittest.TestCase):
    def test_reported_float_one_shortcuts(self):
        compare(self, '''import heapq
print(heapq.nlargest(1.0, [2, 7, 5]))
print(heapq.nsmallest(1.0, [2, 7, 5]))
''', '')

    def test_input_count_skips_length_for_one_and_constructs_invalid_bounded_iterator(self):
        source = '''from heapq import nlargest, nsmallest

class Scores:
    def __len__(self):
        print("length")
        return 3

    def __iter__(self):
        print("iteration")
        return iter([2, 7, 5])

count = float(input())
try:
    print(nlargest(count, Scores()))
except TypeError as error:
    print(str(error))
try:
    print(nsmallest(count, Scores()))
except TypeError as error:
    print(str(error))
'''
        for number in ('1\n', '2\n'):
            with self.subTest(count=number):
                compare(self, source, number)

    def test_full_sort_runs_keys_and_reports_the_first_reached_error(self):
        compare(self, '''from heapq import nlargest, nsmallest

def key(value):
    print("key", value)
    return -value

def failing_key(value):
    print("failing", value)
    raise ValueError("key failure")

try:
    nlargest(n=8.0, iterable=[2, 7, 5], key=key)
except TypeError as error:
    print(str(error))
try:
    nsmallest(9.0, [2, 7, 5], failing_key)
except ValueError as error:
    print(str(error))
''', '')

    def test_nonorderable_counts_follow_length_and_unsized_range_rules(self):
        compare(self, '''from heapq import nlargest, nsmallest

for count in (None, "2", b"2", 2+0j):
    try:
        nlargest(count, [2, 7, 5])
    except TypeError as error:
        print(str(error))
    try:
        nlargest(count, iter([2, 7, 5]))
    except TypeError as error:
        print(str(error))
    try:
        nsmallest(count, iter([2, 7, 5]))
    except TypeError as error:
        print(str(error))
''', '')

    def test_numeric_alternatives_select_integer_or_float_without_conversion(self):
        source = '''from heapq import nlargest
count = 2 if int(input()) else 1.0
print(nlargest(count, [2, 7, 5]))
'''
        for flag in ('0\n', '1\n'):
            with self.subTest(flag=flag):
                compare(self, source, flag)

    def test_nan_and_infinite_counts_use_original_shortcut_comparisons(self):
        compare(self, '''from heapq import nlargest

for count in (float("nan"), float("inf"), float("-inf")):
    try:
        print(nlargest(count, [2, 7, 5]))
    except TypeError as error:
        print(str(error))
print(nlargest(1+0j, [2, 7, 5]))
''', '')

    def test_float_one_calls_source_iterator_again_through_extremum(self):
        compare(self, '''from heapq import nlargest

class Cursor:
    def __iter__(self):
        print("iterate")
        return self

    def __next__(self):
        raise StopIteration()

print(nlargest(1.0, Cursor()))
''', '')

    def test_sized_numeric_buffers_reach_the_slice_error(self):
        compare(self, '''from array import array
from heapq import nlargest, nsmallest

try:
    nlargest(3.0, bytearray(b"cb"))
except TypeError as error:
    print(str(error))
try:
    nsmallest(3.0, array("i", [7, 2]))
except TypeError as error:
    print(str(error))
''', '')
