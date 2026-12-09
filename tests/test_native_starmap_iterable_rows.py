"""Starmap converts each builtin iterable row before invoking its callback."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class StarmapIterableRowsTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'range': '''from itertools import starmap
def score(a, b):
    return a + b
print(list(starmap(score, [range(1, 3), range(9, 3, -3)])))
''',
        'ascii': '''from itertools import starmap
def score(a, b):
    return a + b
print(list(starmap(score, ['AZ'])))
''',
        'unicode': '''from itertools import starmap
def score(a, b):
    return b + a
print(list(starmap(score, ['界🙂'])))
''',
        'bytes': '''from itertools import starmap
def score(a, b):
    return a + b
print(list(starmap(score, [b'AZ'])))
''',
        'range_arity': '''from itertools import starmap
def score(a, b):
    print('called', a, b)
    return a + b
stream = starmap(score, [range(9), range(1, 3)])
try:
    next(stream)
except TypeError:
    print('wrong number of arguments')
print(next(stream))
''',
    }

    def test_builtin_iterable_rows(self):
        for name in ('range', 'ascii', 'unicode', 'bytes'):
            with self.subTest(row=name):
                self.check(name)

    def test_wrong_arity_consumes_only_that_row(self):
        self.check('range_arity')
