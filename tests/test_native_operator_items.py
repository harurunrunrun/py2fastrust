"""Captured operator item callbacks use typed Python subscription semantics."""
import unittest

from test_native_exception_handlers import compare


class OperatorItemTests(unittest.TestCase):
    def test_dictionary_operations_preserve_aliases_and_argument_order(self):
        compare(self, '''from operator import getitem, setitem, delitem

values = {1: 7, 2: 8}
alias = values

def operand(label, value):
    print(label)
    return value

print(getitem(operand('get owner', values), operand('get key', 2)))
print(setitem(operand('set owner', values), operand('set key', 1), operand('set value', 9)))
print(delitem(operand('delete owner', values), operand('delete key', 2)))
print(alias, alias is values)
try:
    delitem(values, 3)
except KeyError as error:
    print(str(error))
''', '', integers=('i64', 'bigint'))

    def test_source_slots_receive_captured_keys_and_ignore_mutation_results(self):
        compare(self, '''import operator

class Routed:
    def __getitem__(self, key):
        print('get', key)
        return 19

    def __setitem__(self, key, value):
        print('set', key, value)
        return "ignored"

    def __delitem__(self, key):
        print('del', key)
        return "ignored"

source = Routed()
a = 7
getter = operator.getitem
setter = operator.setitem
deleter = operator.delitem
print(getter(source, a), setter(source, a, 12), deleter(source, a))
''', '', integers=('i64', 'bigint'))

    def test_builtin_sequences_read_mutate_and_raise_standard_errors(self):
        compare(self, '''from operator import getitem, setitem, delitem

values = [4, 5, 6]
print(getitem(values, -1), getitem(values, slice(1, None)))
print(getitem((4, 'a'), 1), getitem('xyz', 1), getitem(b'ab', 1))
print(setitem(values, 0, 7), delitem(values, 1), values)
try:
    getitem(values, 3)
except IndexError as error:
    print(str(error))
try:
    delitem((2,), 0)
except TypeError as error:
    print(str(error))
try:
    setitem(values, 1)
except TypeError as error:
    print(str(error))
''', '', integers=('i64', 'bigint'))
