"""Callable sentinel iterators invoke and compare only on each pull."""
import unittest

from test_native_exception_handlers import compare


class NativeCallableIteratorTests(unittest.TestCase):
    def test_stdio_readers_and_sentinel(self):
        compare(self, '''import sys
print(list(iter(sys.stdin.readline, "")))
''', 'first\nsecond\n')
        compare(self, '''from sys import stdin as stream
reader = stream.buffer.readline
cursor = iter(reader, b"stop\\n")
print(next(cursor), list(cursor), next(cursor, b"done"), reader())
''', 'first\nsecond\nstop\nremaining\n')

    def test_lazy_calls_and_both_exhaustion_paths(self):
        compare(self, '''source = iter([1, 2, 3, 0, 4])

def pull():
    value = next(source)
    print("pull", value)
    if value == 1:
        raise ValueError("retry")
    return value

cursor = iter(pull, 0)
print("created")
try:
    next(cursor)
except ValueError as error:
    print(error)
print(next(cursor), list(cursor), list(cursor), next(source))

other = iter([5, 6])
pair = iter(other.__next__, 0)
print(list(pair), next(pair, "end"))
try:
    iter(1, 0)
except TypeError as error:
    print(error)
''', '')

    def test_sentinel_first_and_identity_shortcut(self):
        compare(self, '''class Item:
    def __init__(self, label):
        self.label = label

    def __eq__(self, other):
        print("compare", self.label, other.label)
        return self.label == "sentinel"

sentinel = Item("sentinel")
first = Item("actual")
print(next(iter(lambda: first, sentinel), "stopped"))
print(next(iter(lambda: sentinel, sentinel), "identical"))
''', '')

    def test_stop_iteration_from_equality_does_not_close(self):
        compare(self, '''class Sentinel:
    def __eq__(self, other):
        print("compare", other)
        raise StopIteration("from equality")

source = iter([1, 2])
cursor = iter(source.__next__, Sentinel())
for _ in range(2):
    try:
        next(cursor)
    except StopIteration as error:
        print(error)
print(next(cursor, "done"))
''', '')
