"""Explicit list.index bounds follow CPython's slice-index conversion."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ListIndexBoundTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'bad_bounds': '''values = [3, 4]
def arg(label, value):
    print(label)
    return value
try:
    print(values.index(arg('value', 4), arg('start', 0), arg('stop', 2.0)))
except TypeError as error:
    print(str(error))
try:
    print(values.index(4, 1.0))
except TypeError as error:
    print(str(error))
print(values.index(4))
''',
        'dynamic': '''values = [1, 2, 3, 2]
bound = 2 if input() else 2.5
try:
    print(values.index(2, bound))
except TypeError as error:
    print(str(error))
''',
    }
    cases['dynamic_invalid'] = cases['dynamic']
    inputs = {'dynamic': 'valid\n', 'dynamic_invalid': '\n'}

    def test_float_bounds_raise_after_argument_evaluation(self):
        self.check('bad_bounds')

    def test_runtime_types_select_index_conversion(self):
        for name in ('dynamic', 'dynamic_invalid'):
            with self.subTest(case=name):
                self.check(name)
