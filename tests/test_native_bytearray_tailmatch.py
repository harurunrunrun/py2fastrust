"""Prefix and suffix searches preserve the original mutable buffer and call order."""

import shutil
import unittest

from tests import test_native_union_ordering as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class BytearrayTailmatchTests(unittest.TestCase):
    setUpClass = classmethod(execution.NativeUnionOrderingTests.setUpClass.__func__)
    tearDownClass = classmethod(execution.NativeUnionOrderingTests.tearDownClass.__func__)
    compile = execution.NativeUnionOrderingTests.compile
    exercise = execution.NativeUnionOrderingTests.exercise

    def test_boundaries_and_builtin_buffer_patterns(self):
        self.exercise("""from array import array
data = bytearray(b'ABC')
other = data if int(input()) else b'AXC'
print(bytearray(b'ABC').startswith(b'A'), bytearray(b'ABC').endswith(b'C'))
print(other.startswith(array('B', [65])), other.endswith((bytearray(b'ZZ'), b'C')), other.startswith(b'ABC'))
print(data.startswith(data), data.endswith((b'ABC', 3)), data.startswith(()))
print(data.startswith(b'', 4), data.endswith(b'', 3, 3), data.endswith(b'C', -2, None))
print(data.startswith(b'A', False, True), data.endswith(b'B', None, -1))
""", ("0\n", "1\n"), modes=("i64", "bigint"))

    def test_retained_receiver_and_argument_effects(self):
        self.exercise("""data = bytearray(b'ABC')
current = data
saved = data.startswith
descriptor = bytearray.endswith

def change():
    global current
    current = bytearray(b'other')
    data[0] = 66
    return b'B'

print(current.startswith(change()), current.startswith(b'o'), saved(b'B'))
print(descriptor(data, b'C'), bytearray.startswith(data, b'B'))
try:
    descriptor(b'C', b'C')
except TypeError as error:
    print(str(error))
""", ("",), modes=("i64", "bigint"))

    def test_binding_and_pattern_errors(self):
        self.exercise("""data = bytearray(b'ABC')

def mark():
    print('argument')
    return 3

try:
    data.startswith(b'A', start=mark())
except TypeError as error:
    print(str(error))
try:
    data.endswith()
except TypeError as error:
    print(str(error))
try:
    data.endswith(None, 'bad bound')
except TypeError as error:
    print(str(error))
try:
    data.endswith(None)
except TypeError as error:
    print(str(error))
try:
    data.startswith((b'X', 3, b'A'))
except TypeError as error:
    print(str(error))
""", ("",), modes=("i64", "bigint"))


if __name__ == '__main__':
    unittest.main()
