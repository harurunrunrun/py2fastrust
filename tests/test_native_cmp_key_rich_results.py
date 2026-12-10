"""Sorting uses Python rich comparison and truth for comparison-key results."""
import unittest

from test_native_exception_handlers import compare


class CmpKeyRichResultTests(unittest.TestCase):
    def test_reported_source_object_compares_against_zero(self):
        compare(self, '''from functools import cmp_to_key

class Direction:
    def __init__(self, delta):
        self.delta = delta

    def __lt__(self, other):
        return self.delta < other

def compare(a, b):
    return Direction(a - b)

print(sorted([2, 1], key=cmp_to_key(compare)))
''', '')

    def test_list_sort_observes_non_boolean_comparison_results_in_order(self):
        compare(self, '''from functools import cmp_to_key

class Decision:
    def __init__(self, state):
        self.state = state

    def __bool__(self):
        print("truth", self.state)
        return self.state

class Direction:
    def __init__(self, delta):
        self.delta = delta

    def __lt__(self, zero):
        print("compare to", zero)
        return Decision(self.delta < zero)

def compare(a, b):
    print("callback", a, b)
    return Direction(a - b)

items = [3, 1, 2]
items.sort(key=cmp_to_key(compare), reverse=True)
print(items)
''', '')

    def test_native_numeric_result_can_share_a_sort_with_source_results(self):
        compare(self, '''from functools import cmp_to_key

class Direction:
    def __init__(self, delta):
        self.delta = delta

    def __lt__(self, zero):
        return self.delta < zero

def compare(a, b):
    if a % 2:
        return Direction(a - b)
    return a - b

print(sorted([4, 2, 3, 1], key=cmp_to_key(compare)))
''', '')

    def test_declined_comparison_preserves_python_type_error(self):
        compare(self, '''from functools import cmp_to_key

class Direction:
    def __lt__(self, zero):
        return NotImplemented

def compare(a, b):
    return Direction()

try:
    sorted([2, 1], key=cmp_to_key(compare))
except TypeError as error:
    print(str(error))
''', '')

    def test_exception_preserves_the_original_comparison_frames(self):
        compare(self, '''from functools import cmp_to_key

class Direction:
    def __lt__(self, zero):
        raise LookupError("comparison")

def compare(a, b):
    return Direction()

print(sorted([2, 1], key=cmp_to_key(compare)))
''', '')
