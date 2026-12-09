"""Tuple and deque index search their bounded window without changing indices."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class TupleDequeIndexBoundsTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'tuple': '''fixed = (4, 'label', 4, 9)
print(fixed.index(4, 1), fixed.index(4, -3, -1))
values = tuple(map(int, input().split()))
print(values.index(4, 1, 3), values.index(4, -40))
try:
    print(values.index(4, 3, 1))
except ValueError as error:
    print(str(error))
try:
    print(fixed.index(4, 0, 3.0))
except TypeError as error:
    print(str(error))
''',
        'deque': '''from collections import deque
values = deque([4, 7, 4, 9])
def bound(label, value):
    print(label)
    return value
try:
    print(values.index(4, bound('start', 1)), values.index(4, -3, bound('stop', -1)))
    print(values.index(4, 3, 1))
except ValueError as error:
    print(str(error))
try:
    print(values.index(4, bound('invalid', 0.0), bound('end', 3)))
except TypeError as error:
    print(str(error))
''',
    }
    inputs = {'tuple': '4 7 4 9\n'}

    def test_fixed_and_materialized_tuple_bounds(self):
        self.check('tuple')

    def test_deque_bounds_and_error_order(self):
        self.check('deque')
