"""Saved list item getters retain the receiver and raise index errors at runtime."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class CapturedListIndexTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'caught': '''tiles = [6, 3]
get = tiles.__getitem__
def value():
    print('argument evaluated')
    return 1.0
try:
    print(get(value()))
except TypeError as error:
    print(str(error))
try:
    print(get(None))
except TypeError as error:
    print(str(error))
tiles[1] = 4
print(get(1))
''',
        'dynamic': '''get = [6, 3].__getitem__
index = 1 if input() else 1.0
try:
    print(get(index))
except TypeError as error:
    print(str(error))
''',
    }
    cases['invalid'] = cases['dynamic']
    inputs = {'dynamic': 'valid\n', 'invalid': '\n'}

    def test_invalid_arguments_are_catchable(self):
        self.check('caught')

    def test_finite_index_types(self):
        for name in ('dynamic', 'invalid'):
            with self.subTest(case=name):
                self.check(name)
