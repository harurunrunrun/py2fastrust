"""Direct and retained iterator __next__ methods advance the same cursor."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class BoundIteratorNextTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'list': '''cursor = iter([3, 5, 7])
pull = cursor.__next__
print(cursor.__next__(), next(cursor), pull())
try:
    pull()
except StopIteration:
    print('stopped')
''',
        'zip': '''left = iter([3, 4, 5])
cursor = zip(left, [6, 7, 8])
pull = cursor.__next__
print(callable(pull), pull(), cursor.__next__(), next(left))
print(next(cursor, None))
''',
        'invalid': '''cursor = iter([3, 5])
pull = cursor.__next__
def value():
    print('argument')
    return 1
try:
    cursor.__next__(value())
except TypeError as error:
    print(str(error))
try:
    pull(value=value())
except TypeError as error:
    print(str(error))
print(pull(), next(cursor))
''',
    }

    def test_list_cursor_and_stop_iteration(self):
        self.check('list')

    def test_zip_shares_inputs(self):
        self.check('zip')

    def test_signature_errors_do_not_advance_the_cursor(self):
        self.check('invalid')
