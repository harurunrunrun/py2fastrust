"""Native ordering operations of collections.OrderedDict."""
import unittest

from test_native_exception_handlers import compare


class NativeOrderedDictTests(unittest.TestCase):
    def test_ordered_removal_and_shared_identity(self):
        compare(self, '''from collections import OrderedDict
windows = OrderedDict([(1, 5), (2, 2)])
alias = windows
windows.move_to_end(1)
print(windows.popitem(last=False))
move = alias.move_to_end
pop = alias.popitem
windows[3] = 30
windows[4] = 40
move(key=4, last=False)
print(windows is alias, pop(False), pop(), alias)
''', '')

    def test_last_truth_and_errors(self):
        compare(self, '''import collections as c

class Flag:
    def __bool__(self):
        print("truth")
        return False

mapping = c.OrderedDict({1: 2, 3: 4})
move = mapping.move_to_end
try:
    move(99, last=Flag())
except KeyError as error:
    print(error)
print(mapping.popitem(last=Flag()))
print(mapping.popitem())
try:
    mapping.popitem()
except KeyError as error:
    print(error)
try:
    mapping.move_to_end()
except TypeError as error:
    print(error)
''', '')
