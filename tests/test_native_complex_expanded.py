"""complex(*values) exhausts the iterable, then binds 0-2 numbers (#596)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''print(complex(*[3, 4]))
pts = [(1, 2), (3.5, -1)]
print([complex(*p) for p in pts], complex(*[]), complex(*(x for x in [2])), complex(*[True, 2]))
print(complex(*range(2)), complex(*map(int, "56")))
try:
    complex(*[1, 2, 3])
except TypeError as e:
    print(e)
'''

UNCAUGHT = '''values = [1, 2, 3]
print("before")
print(complex(*values))
'''


class ComplexExpandedTests(unittest.TestCase):
    def test_expanded_numbers(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))

    def test_arity_error(self):
        compare(self, UNCAUGHT, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
