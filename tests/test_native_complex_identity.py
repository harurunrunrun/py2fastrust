"""A complex value is never identical to an object of another type (#605)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''p = 1j
print(p is not None, p is None, None is p, None is not p)
q = None if len("a") > 5 else 2j
print(q is None, q is not None)
def side():
    print("evaluated")
    return 3j
print(side() is not None)
'''


class ComplexIdentityTests(unittest.TestCase):
    def test_complex_against_none(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
