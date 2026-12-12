"""A bound tuple.__getitem__ indexes its runtime-length tuple (#613)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''a = tuple(range(3))
print(max(range(3), key=a.__getitem__))
b = tuple(x * x for x in [3, 1, 2])
f = b.__getitem__
print(sorted(range(3), key=f), f(-1))
try:
    f(5)
except IndexError as e:
    print(e)
'''

BAD_INDEX = '''b = tuple(range(2))
f = b.__getitem__
print(f(True))
print(f("x"))
'''


class TupleGetitemMethodTests(unittest.TestCase):
    def test_key_and_indexing(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))

    def test_non_integer_index(self):
        compare(self, BAD_INDEX, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
