"""Compiled generated NamedTuple helpers compared with CPython."""

import unittest

from test_native_exception_handlers import compare


EXACT = '''from typing import NamedTuple

class Move(NamedTuple):
    gain: int

print(Move(7)._replace(gain=9).gain)
print(Move(7)._asdict()["gain"])
print(Move._make((7,)).gain)
'''


STATE = '''from typing import NamedTuple

class Pair(NamedTuple):
    number: int
    items: list

items = [1]
original = Pair(7, items)
updated = original._replace(number="new")
mapping = updated._asdict()
mapping["number"] = "edited"
items.append(2)
print(original.number, updated.number, mapping["number"], mapping["items"])
print(list(mapping), original.items, mapping["items"])
print(original._make(iter([9, 10])))
'''


CONSUMP = '''from typing import NamedTuple

class Pair(NamedTuple):
    left: int
    right: int

def logged(i):
    print("yield", i)
    return i * 2

cursor = map(logged, [1, 2, 3])
try:
    Pair._make(cursor)
except TypeError as error:
    print(str(error))
print(next(cursor, -1))

print(Pair._make(iterable=[5, 9]))
try:
    Pair._make(iter([]))
except TypeError as error:
    print(str(error))
try:
    Pair._make(3)
except TypeError as error:
    print(str(error))
'''


ERRORS = '''from typing import NamedTuple

class Score(NamedTuple):
    value: int

def noted(i):
    print("eval", i)
    return i

try:
    Score(noted(1))._replace(unknown=noted(2), extra=noted(3))
except TypeError as error:
    print(str(error))
try:
    Score(5)._replace(3)
except TypeError as error:
    print(str(error))
try:
    Score(5)._asdict(ignored=noted(4))
except TypeError as error:
    print(str(error))
try:
    Score._make()
except TypeError as error:
    print(str(error))
try:
    Score._make((5, 7))
except TypeError as error:
    print(str(error))
'''


EMPTY = '''from typing import NamedTuple

class Nothing(NamedTuple):
    pass

print(Nothing._make(()), Nothing()._replace(), Nothing()._asdict())
print(Nothing._make(iter([])))
'''


class NativeNamedTupleHelperTests(unittest.TestCase):
    def test_exact_reported_examples(self):
        compare(self, EXACT, '', integers=('i64', 'bigint'))

    def test_updated_fields_and_mapping_keep_mutable_values(self):
        compare(self, STATE, '', integers=('i64', 'bigint'))

    def test_make_consumes_the_full_iterator_before_length_check(self):
        compare(self, CONSUMP, '', integers=('i64', 'bigint'))

    def test_helper_binding_and_field_errors(self):
        compare(self, ERRORS, '', integers=('i64', 'bigint'))

    def test_empty_record(self):
        compare(self, EMPTY, '', integers=('i64', 'bigint'))
