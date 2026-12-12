"""Starred iterators and generators inside list displays (#599)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''a = [*map(int, "1 2".split())]
print(a)
b = [0, *"ab", *(x * x for x in range(3)), *range(2), *{5: 1}, 9]
print(b)
def noisy(tag):
    print("enter", tag)
    yield tag
print([print("first") or 1, *noisy("g"), print("last") or 2])
'''


class StarredDisplayIterableTests(unittest.TestCase):
    def test_iterators_generators_and_order(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
