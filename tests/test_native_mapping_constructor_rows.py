"""Dictionary constructors unpack typed iterable entries in source order."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class MappingConstructorRowsTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'list_range_and_shared_value': '''from collections import defaultdict
print(dict([[1, 2]])[1])
print(defaultdict(int, [[1, 2]])[1])
print(defaultdict(int, [range(2)])[0])
print(defaultdict(int, ([key, key + 1] for key in range(3)))[2])
value = [1]
row = [5, value]
mapping = dict([row])
value.append(8)
print(mapping[5], mapping[5] is value)
''',
        'invalid_lengths': '''from collections import defaultdict
try:
    dict([[1, 2], [3]])
except ValueError as error:
    print(str(error))
try:
    defaultdict(int, [range(3)])
except ValueError as error:
    print(str(error))
''',
    }

    def test_list_and_range_entries_preserve_pair_types_and_handles(self):
        self.check('list_range_and_shared_value')

    def test_wrong_pair_lengths_report_the_entry_index(self):
        self.check('invalid_lengths')
