"""Decimal arithmetic and scale follow the default CPython context."""
import unittest

from test_native_exception_handlers import compare


class NativeDecimalTests(unittest.TestCase):
    def test_construction_precision_and_signed_zero(self):
        compare(self, '''import decimal
from decimal import Decimal

value = Decimal(input())
print(value + Decimal("0.10"), value - Decimal("1.0"))
print(Decimal(".5") * Decimal("1.20"), 3 * value, 1 + value)
print(repr(Decimal("1002.010")), Decimal("1_E+00003"), Decimal("٠١.٢"))
print(Decimal("-0.00") * Decimal(2), Decimal("-0") + Decimal("-0.0"))
print(Decimal("0E-6"), Decimal("0E-7"), Decimal())
print(Decimal("1.2345678901234567890123456785") + Decimal(0))
print(Decimal("1.2345678901234567890123456795") + Decimal(0))
print(Decimal("10000000000000000000000000000") - Decimal("0.1"))
print(Decimal("-10000000000000000000000000") + Decimal("-0.1"))
print(Decimal("1e40") + Decimal("1e-9999999"))
print(Decimal("-0") == 0, Decimal("1.2") < 2, 3 > Decimal("2.50"))
print(not Decimal("0.00"), bool(value), decimal.Decimal(value))
''', '0.15\n')

    def test_subnormal_and_trapped_operations(self):
        compare(self, '''from decimal import Decimal

print(Decimal("5e-1000027") + Decimal(0))
print(Decimal("5e-1000027") + Decimal("1e-1000030"))
print(Decimal("-5e-1000027") - Decimal("1e-1000030"))
print(Decimal("-Infinity") * Decimal("-10"), Decimal("NaN00") + Decimal(1))
for value in ("xyz", "1e9999999999999999999"):
    try:
        Decimal(value)
    except ArithmeticError as err:
        print(err)
try:
    print(Decimal("1e999999") * Decimal(10))
except ArithmeticError as err:
    print(err)
try:
    print(Decimal("Infinity") + Decimal("-Infinity"))
except ArithmeticError as err:
    print(err)
''', '')
