"""Sorting calls the reverse object's truth protocol in CPython order."""
import unittest

from test_native_exception_handlers import compare


ORDER = '''class Direction:
    def __init__(self, rows):
        self.rows = rows

    def __bool__(self):
        self.rows.append(45)
        print("direction", self.rows)
        return True

rows = [4, 1, 3, 5]
mode = Direction(rows)

def key(value):
    print("key", value, rows)
    return value

print(sorted(rows, key=key, reverse=mode))
print(rows)
rows.sort(reverse=mode, key=key)
print(rows)
'''


EXCEPTIONS = '''class Length:
    def __len__(self):
        print("direction length")
        return 1

class Failure:
    def __init__(self, rows):
        self.rows = rows

    def __bool__(self):
        self.rows.append(7)
        raise RuntimeError("direction failed")

def key(value):
    print("key", value)
    return value

rows = [2, 1]
try:
    rows.sort(reverse=Failure(rows), key=key)
except RuntimeError as error:
    print(error, rows)

empty = []
empty.sort(reverse=Length(), key=key)
print(empty)

def items():
    print("yield", 3)
    yield 3
    print("yield", 1)
    yield 1

print(sorted(items(), reverse=Length(), key=key))
'''


class NativeSortReverseTruthTests(unittest.TestCase):
    def test_reverse_callback_precedes_key_and_list_detachment(self):
        compare(self, ORDER, '', integers=('i64', 'bigint'))

    def test_reverse_errors_and_length_protocol(self):
        compare(self, EXCEPTIONS, '', integers=('i64', 'bigint'))
