"""Native array indexing through retained and immediate bound methods."""
import unittest

from test_native_exception_handlers import compare


class ArrayBoundGetitemTests(unittest.TestCase):
    def test_key_and_saved_receiver(self):
        compare(self, '''from array import array

costs = array('i', [5, 2, 9])
alias = costs
key = costs.__getitem__
print(min(range(3), key=key), max(range(3), key=costs.__getitem__))
alias[2] = -1
costs = array('i', [20, 30])
print(key(-1), key(True), costs.__getitem__(0))
print(min(range(3), key=key))
''', '')

    def test_builtin_index_and_binding_errors(self):
        compare(self, '''from array import array

key = array('i', [7]).__getitem__
try:
    key('0')
except TypeError as error:
    print(error)
try:
    key()
except TypeError as error:
    print(error)
try:
    key(index=0)
except TypeError as error:
    print(error)
try:
    key(3)
except IndexError as error:
    print(error)
''', '')
