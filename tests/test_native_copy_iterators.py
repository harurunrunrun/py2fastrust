"""Shallow copies keep the CPython ownership and position of builtin cursors."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class IteratorCopyTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'list': '''from copy import copy
rows = [[3], [5], [7]]
original = iter(rows)
print(next(original))
saved = copy(original)
first = next(original)
first.append(8)
print(first, next(saved), saved is original)
rows.append([9])
print(list(original), list(saved))
exhausted_copy = copy(original)
rows.append([10])
print(list(exhausted_copy))
''',
        'shrink': '''from copy import copy
rows = [1, 2, 3]
original = iter(rows)
next(original)
next(original)
rows.pop()
rows.pop()
saved = copy(original)
rows.append(4)
rows.append(5)
print(list(original), list(saved))
''',
        'zip': '''from copy import copy
left = iter([3, 4, 5])
original = zip(left, [6, 7, 8, 9], strict=True)
print(next(original))
saved = copy(original)
print(next(original), next(saved), saved is original)
try:
    next(saved)
except ValueError as error:
    print(str(error))
print(list(original), list(saved))
''',
    }

    def test_list_copy_has_independent_position_and_shared_source(self):
        self.check('list')

    def test_list_copy_clamps_position_after_shrink(self):
        self.check('shrink')

    def test_zip_copy_shares_input_cursors_and_keeps_strict(self):
        self.check('zip')
