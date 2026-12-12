"""Builtins wait for element types that are still empty on early passes (#608, #618)."""
import unittest

from test_native_exception_handlers import compare


GCD = '''from math import gcd, lcm, isqrt
def parts():
    yield (2, 4)
    yield (9, 6)
for a, b in parts():
    print(gcd(a, b), lcm(a, b), isqrt(a * b))
'''

COMPLEX = '''rows = ["1 2", "3 -4"]
print([complex(a, b) for a, b in (map(int, s.split()) for s in rows)])
print([abs(complex(a, b)) for a, b in (map(int, s.split()) for s in rows)])
'''


class ProvisionalElementArgumentTests(unittest.TestCase):
    def test_math_arguments_from_generator(self):
        compare(self, GCD, '', integers=('i64', 'bigint'))

    def test_complex_arguments_from_mapped_rows(self):
        compare(self, COMPLEX, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
