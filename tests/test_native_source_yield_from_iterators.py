"""yield from delegates to source generators and builtin iterators (#593)."""
import unittest

from test_native_exception_handlers import compare


DELEGATES = '''def inner(k):
    for i in range(k):
        yield i * 10

def outer(n):
    yield -1
    yield from inner(n)
    yield from range(2)
    yield from "ab"
    yield from (x for x in [7, 8])
    yield from (5, 6)
    yield -2

print(list(outer(3)))
for v in outer(1):
    print(v, end=" ")
print()
'''

LAZY = '''def noisy(tag):
    print("start", tag)
    yield tag
    print("end", tag)

def outer():
    yield from noisy("a")
    print("between")
    yield from noisy("b")

it = outer()
print(next(it))
print(next(it))
print(list(it))
'''

ERROR = '''def bad():
    yield 1
    yield 1 // 0

def outer():
    yield from bad()

print(list(outer()))
'''


class SourceYieldFromIteratorTests(unittest.TestCase):
    def test_generator_and_builtin_delegates(self):
        compare(self, DELEGATES, '', integers=('i64', 'bigint'))

    def test_delegation_is_lazy(self):
        compare(self, LAZY, '', integers=('i64', 'bigint'))

    def test_delegate_error_propagates(self):
        compare(self, ERROR, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
