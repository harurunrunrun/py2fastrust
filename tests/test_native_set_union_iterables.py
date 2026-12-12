"""set.union with tuples, lists and other iterables (#616)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''black = {1, 2}
extra = tuple(range(4))
print(sorted(black.union(extra)))
print({5, 1}.union([3, 1], range(2), {9}), black)
u = {"a"}.union("bc")
print(sorted(u), len(u))
print({100, 7, -3}.union([64, 1000, -3, 33]), {8}.union(x * 8 for x in range(4)))
'''


class SetUnionIterableTests(unittest.TestCase):
    def test_union_iterables(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
