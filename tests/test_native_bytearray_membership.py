"""Bytearray membership follows CPython's byte and buffer search protocols."""

import shutil
import unittest

from tests import test_native_union_ordering as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class BytearrayMembershipTests(unittest.TestCase):
    setUpClass = classmethod(execution.NativeUnionOrderingTests.setUpClass.__func__)
    tearDownClass = classmethod(execution.NativeUnionOrderingTests.tearDownClass.__func__)
    compile = execution.NativeUnionOrderingTests.compile
    exercise = execution.NativeUnionOrderingTests.exercise

    def test_integer_and_finite_buffer_needles(self):
        self.exercise("""data = bytearray(b'\\x00ab\\xff')
value = int(input())
needle = value if value < 0 else b'ab' if value == 0 else bytearray(b'xx')
try:
    print(needle in data, needle not in data)
except ValueError as error:
    print(str(error))
print(98 in data, 255 in data, False in data, True not in data)
print(b'' in bytearray(), b'a' not in bytearray(), data in data)
try:
    print(256 in data)
except ValueError as error:
    print(str(error))
""", ("-1\n", "0\n", "1\n"), modes=("i64", "bigint"))

    def test_buffer_search_and_operand_effects(self):
        self.exercise("""from array import array
needle = bytearray(b'z')

def haystack():
    needle[0] = 98
    return bytearray(b'ab')

print(needle in haystack())
print(needle in b'ab', array('B', [98]) in bytearray(b'ab'))
wide = array('h', [0x4142])
print(wide in bytearray(b'X' + wide.tobytes() + b'Y'))
data = bytearray(b'a' * 80 + b'b')
print(b'a' * 32 + b'b' in data, b'a' * 32 + b'c' not in data, b'aab' in data)
""", ("",), modes=("i64", "bigint"))

    def test_non_buffer_and_giant_integer_errors(self):
        self.exercise("""data = bytearray(b'ab')
try:
    print('a' in data)
except TypeError as error:
    print(str(error))
try:
    print(None not in data)
except TypeError as error:
    print(str(error))
try:
    print((1 << 200) in data)
except ValueError as error:
    print(str(error))
""", ("",), modes=("bigint",))


if __name__ == '__main__':
    unittest.main()
