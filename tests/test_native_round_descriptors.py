"""Explicit and retained numeric __round__ methods follow CPython's binding."""

import unittest

from test_native_exception_handlers import compare


class RoundDescriptorTests(unittest.TestCase):
    def test_bound_and_unbound_rounding(self):
        compare(self, '''from enum import IntEnum
class Score(IntEnum):
    POINTS = 135
print((135).__round__(-1), (2.675).__round__(2))
print((2.5).__round__(), (-2.5).__round__(None), (-2.5).__round__(0))
print(int.__round__(125, -1), float.__round__(2.675, 2))
print(bool.__round__(True, -1), int.__round__ is bool.__round__)
print(Score.POINTS.__round__(-1), int.__round__(Score.POINTS, -1))
number = 135
saved = number.__round__
number = 115
print(saved(-1), number.__round__(-1), type(saved).__name__)
descriptor = type(2.0).__round__
print(descriptor(2.675, 2), repr(descriptor), type(descriptor).__name__)
''','')

    def test_binding_errors_and_index_callbacks(self):
        compare(self, '''def observe(label, value):
    print(label)
    return value

class Digits:
    def __index__(self):
        print("index")
        return 2

class BadIndex:
    def __index__(self):
        print("bad index")
        return "wrong"

print((2.675).__round__(Digits()), int.__round__(135, Digits()))
try:
    int.__round__(observe("receiver", 2.5), ndigits=observe("keyword", Digits()))
except TypeError as error:
    print(error)
try:
    int.__round__(ndigits=observe("missing receiver", 2))
except TypeError as error:
    print(error)
try:
    float.__round__(2.675, ndigits=Digits())
except TypeError as error:
    print(error)
try:
    (True).__round__(ndigits=1)
except TypeError as error:
    print(error)
saved = True.__round__
try:
    saved(ndigits=1)
except TypeError as error:
    print(error)
try:
    (2.675).__round__(1, 2)
except TypeError as error:
    print(error)
try:
    (2).__round__(BadIndex())
except TypeError as error:
    print(error)
try:
    (2).__round__("two")
except TypeError as error:
    print(error)
''','')

    def test_dynamic_round_receiver_and_number_of_digits(self):
        source = '''branch = int(input())
number = 2.675 if branch else 135
method = number.__round__
digits = 2 if branch else None
print(method(digits), number.__round__(-1))
'''
        for flag in ('0\n','1\n'):
            with self.subTest(flag=flag):
                compare(self,source,flag)
