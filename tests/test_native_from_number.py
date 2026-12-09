"""The numeric-only class methods match CPython without parsing text."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class FromNumberTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'builtin': '''print(float.from_number(3), float.from_number(True))
x = -0.0
print(float.from_number(x))
print(complex.from_number(3+2j), complex.from_number(True), complex.from_number(x))
nan = float('nan')
print([float.from_number(nan)] == [nan])
''',
        'reject_text': '''value = '3' if input() else 3
try:
    print(float.from_number(value))
except TypeError as error:
    print(str(error))
try:
    print(complex.from_number(b'3'))
except TypeError as error:
    print(str(error))
print(float(value))
''',
        'slots': '''class Real:
    def __float__(self):
        print('float slot')
        return -2.5
class Imaginary:
    def __complex__(self):
        print('complex slot')
        return 2j
print(float.from_number(Real()), complex.from_number(Real()), complex.from_number(Imaginary()))
''',
        'arity': '''def argument():
    print('argument evaluated')
    return 3
try:
    print(float.from_number(number=argument()))
except TypeError as error:
    print(str(error))
print(complex.from_number(argument(), argument()))
''',
    }
    inputs = {'reject_text': 'text\n'}

    def test_builtin_values(self):
        self.check('builtin')

    def test_numeric_strings_are_rejected(self):
        self.check('reject_text')

    def test_source_conversion_slots(self):
        self.check('slots')

    def test_binding_evaluates_arguments_before_rejecting(self):
        self.check('arity')
