"""Explicit builtin format slots use Python's format engine and binding errors."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class BuiltinFormatMethodTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'formats': '''print((12).__format__('04d'))
print((1.25).__format__('.1f'))
print('A'.__format__('*>3s'))
print(True.__format__(''), True.__format__('d'))
''',
        'errors': '''def argument():
    print('argument evaluated')
    return None
try:
    'A'.__format__(argument())
except TypeError as error:
    print(str(error))
try:
    True.__format__(format_spec=argument())
except TypeError as error:
    print(str(error))
try:
    (12).__format__()
except TypeError as error:
    print(str(error))
print((1.25).__format__('d'))
''',
        'dynamic': '''value = 12 if int(input()) else 'A'
spec = input()
print(value.__format__(spec))
''',
    }
    inputs = {'dynamic': '0\n*>3s\n'}

    def test_builtin_receivers(self):
        self.check('formats')

    def test_signature_and_format_errors(self):
        self.check('errors')

    def test_finite_receiver_types(self):
        self.check('dynamic')
