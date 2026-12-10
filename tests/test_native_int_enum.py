"""Typed IntEnum members preserve aliases, names and integer operations."""
import unittest

from test_native_exception_handlers import compare


class NativeIntEnumTests(unittest.TestCase):
    def test_members_aliases_values_and_display(self):
        compare(self, '''from enum import IntEnum as Code

class Mode(Code):
    SCORE = 4
    SAME = SCORE
    ZERO = 0
    NEGATIVE = -7

print(int(Mode.SCORE), Mode.SAME is Mode.SCORE, Mode.SAME.name)
print(Mode.NEGATIVE.value, Mode.ZERO.name, repr(Mode.NEGATIVE), str(Mode.SCORE))
print(Mode.SAME + 3, 5 - Mode.NEGATIVE, Mode.ZERO == 0, Mode.SAME > Mode.NEGATIVE)
print(bool(Mode.ZERO), bool(Mode.NEGATIVE), Mode.__name__)
''', '')

    def test_integer_lookup_preserves_singletons(self):
        compare(self, '''import enum

class Category(enum.IntEnum):
    LOW = 1
    HIGH = 9

value = int(input())
print(Category(value), Category(value) is Category.HIGH, Category(True).name)
try:
    Category(2)
except ValueError as error:
    print(error)
''','9\n')
