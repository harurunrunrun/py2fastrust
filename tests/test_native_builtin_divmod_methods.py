"""Explicit __divmod__ calls use the selected builtin slot and no reflection."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class DivmodMethodTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'numeric': '''print((17).__divmod__(5), (-17).__divmod__(5))
print((17.5).__divmod__(5), (-17.5).__divmod__(5.0))
print(True.__divmod__(2))
print((17).__divmod__(5.0) is NotImplemented, divmod(17, 5.0))
print((17.5).__divmod__('5'))
''',
        'errors': '''def value():
    print('argument evaluated')
    return 2
try:
    (17).__divmod__(divisor=value())
except TypeError as error:
    print(str(error))
try:
    (17.5).__divmod__()
except TypeError as error:
    print(str(error))
print((17).__divmod__(0))
''',
    }

    def test_direct_numeric_slots(self):
        self.check('numeric')

    def test_signature_and_division_errors(self):
        self.check('errors')
