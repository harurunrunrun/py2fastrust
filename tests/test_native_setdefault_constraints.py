"""Dictionary defaults publish their value and allocation constraints."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class SetdefaultConstraintTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'nested_fold': '''rows = {}
for n in [1, 2, 5]:
    rows.setdefault(0, []).append((n, n + 1))
total = 0
for row in rows.values():
    a, b = row[0]
    for x, y in row:
        if x > b:
            total += b - a
            a, b = x, y
        else:
            b = y
print(total)
''',
        'present_and_absent': '''rows = {0: [1]}
fallback = [2]
chosen = rows.setdefault(int(input()), fallback)
chosen.append(3)
print(rows, fallback)
''',
    }

    def test_numeric_fold_of_values(self):
        self.check('nested_fold')

    def test_preserves_existing_value_and_default_identity(self):
        for data in ('0\n', '1\n'):
            with self.subTest(data=data):
                self.inputs = {'present_and_absent': data}
                self.check('present_and_absent')
