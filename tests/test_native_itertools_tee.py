"""The native tee adapter shares one cursor and keeps each branch position."""
import unittest

from test_native_exception_handlers import compare


class NativeItertoolsTeeTests(unittest.TestCase):
    def test_reported_unpack_and_consumption(self):
        compare(self, '''from itertools import tee
first, second = tee(range(3))
print(next(first), list(second), list(first))
''', '')

    def test_lazy_source_and_nested_tee(self):
        compare(self, '''import itertools as it

def observe(value):
    print("pull", value)
    if value == 7:
        raise ValueError("seven")
    return value

source = map(observe, [3, 4, 7, 5])
a, b = it.tee(source)
print("forked")
print(next(a), next(source))
x, y = it.tee(a)
print(x is a, x is y)
try:
    print(next(x))
except ValueError as error:
    print(error)
print(next(y), list(a), list(b), list(x))
''', '')

    def test_branch_count_and_binding_errors(self):
        compare(self, '''from itertools import tee
n = int(input())
for cursor in tee(range(3), n):
    print(list(cursor))
print(tee(32, 0))
for count in [1, -1]:
    try:
        tee(32, count)
    except (ValueError, TypeError) as error:
        print(error)
try:
    tee(range(3), n=2)
except TypeError as error:
    print(error)
try:
    tee(range(3), 1.2)
except TypeError as error:
    print(error)
''', '3\n')
