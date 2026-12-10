"""operator.length_hint uses live typed sequence and helper callback state."""

import unittest

from test_native_exception_handlers import compare


PINNED = '''from operator import length_hint

print(length_hint(iter([7, 8])))
'''


PROVIDERS = '''import operator
from itertools import repeat

measure = operator.length_hint
values = [7, 8]
cursor = iter(values)
print(measure(cursor), next(cursor))
values.append(9)
print(measure(cursor, -4), list(cursor), measure(cursor, -4))
print(measure(reversed(values)), measure(iter(range(5))), measure(iter((1, "a"))))
print(measure(iter({"a": 1, "b": 2})), measure({"a": 1}))
print(measure(repeat(3, 4), -8), measure(repeat(3), -8))
print(measure((x for x in values), -10), measure(None, -11))
'''


SOURCE = '''from operator import length_hint

class Default:
    def __index__(self):
        print("default")
        return -4

class Exact:
    def __len__(self):
        print("length")
        return 6
    def __length_hint__(self):
        print("should not run")
        return 8

class Fallback:
    def __len__(self):
        print("length unavailable")
        raise TypeError("missing")
    def __length_hint__(self):
        print("hint")
        return 5

class Unknown:
    def __length_hint__(self):
        print("no hint")
        return NotImplemented

class Declined:
    def __length_hint__(self):
        print("raise hint")
        raise TypeError("declined")

print(length_hint(Exact(), Default()))
print(length_hint(Fallback(), Default()))
print(length_hint(Unknown(), Default()))
print(length_hint(Declined(), Default()))
'''


FAILURES = '''from operator import length_hint

class BadSize:
    def __len__(self):
        print("length must not run")
        return 1

class Negative:
    def __length_hint__(self):
        return -3

class Wrong:
    def __length_hint__(self):
        return "wrong"

try:
    length_hint(BadSize(), 0.5)
except TypeError as error:
    print(str(error))
try:
    length_hint(Negative())
except ValueError as error:
    print(str(error))
try:
    length_hint(Wrong())
except TypeError as error:
    print(str(error))
try:
    length_hint()
except TypeError as error:
    print(str(error))
try:
    length_hint([], default=1)
except TypeError as error:
    print(str(error))
try:
    length_hint([], 1, 2)
except TypeError as error:
    print(str(error))
'''


class NativeOperatorLengthHintTests(unittest.TestCase):
    def test_reported_list_iterator(self):
        compare(self, PINNED, '', integers=('i64', 'bigint'))

    def test_builtin_sizes_and_live_remaining_lengths(self):
        compare(self, PROVIDERS, '', integers=('i64', 'bigint'))

    def test_source_slots_and_default_order(self):
        compare(self, SOURCE, '', integers=('i64', 'bigint'))

    def test_argument_and_hint_errors(self):
        compare(self, FAILURES, '', integers=('i64', 'bigint'))

    def test_default_must_fit_signed_platform_size(self):
        compare(self, 'from operator import length_hint\nlength_hint([], 10**50)\n', '', integers=('bigint',))
