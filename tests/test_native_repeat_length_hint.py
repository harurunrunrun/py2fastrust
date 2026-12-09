"""Direct repeat length hints report the state shared by iterator aliases."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class RepeatLengthHintTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'remaining': '''from itertools import repeat
active = repeat(7, 2)
alias = active
print(active.__length_hint__())
next(alias)
print(active.__length_hint__())
list(alias)
print(active.__length_hint__(), repeat(5, -1).__length_hint__())
''',
        'unbounded': '''from itertools import repeat
stream = repeat(7)
try:
    print(stream.__length_hint__())
except TypeError as error:
    print(str(error))
print(next(stream))
''',
        'extra_argument': '''from itertools import repeat
def value():
    print('argument evaluated')
    return 3
print(repeat(7, 2).__length_hint__(value()))
''',
    }

    def test_finite_repeat(self):
        self.check('remaining')

    def test_infinite_repeat(self):
        self.check('unbounded')

    def test_invalid_arity_evaluates_arguments(self):
        self.check('extra_argument')
