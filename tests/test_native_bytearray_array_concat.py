"""Concatenation writes packed numeric array buffers into a bytearray."""

import shutil
import unittest

from tests import test_native_union_ordering as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class BytearrayArrayConcatTests(unittest.TestCase):
    setUpClass = classmethod(execution.NativeUnionOrderingTests.setUpClass.__func__)
    tearDownClass = classmethod(execution.NativeUnionOrderingTests.tearDownClass.__func__)
    compile = execution.NativeUnionOrderingTests.compile
    exercise = execution.NativeUnionOrderingTests.exercise

    def test_single_byte_arrays_and_inplace_aliases(self):
        self.exercise("""from array import array
data = bytearray(b'a')
alias = data
suffix = array('B', [98, 0, 255])
copy = data + suffix
print(copy, data, copy is data)
data += suffix
data += array('b', [-1, -128])
data += array('B')
suffix[0] = 0
print(data, alias, data is alias, copy, suffix)
""", ("",), modes=("i64", "bigint"))

    def test_wider_buffers_keep_the_native_byte_representation(self):
        self.exercise("""from array import array
data = bytearray()
integers = array('i', [0x01020304, -1])
integers.byteswap()
floating = array('d', [-0.0, 1.5])
print(bytes(data + integers) == integers.tobytes())
data += integers
data += floating
print(bytes(data) == integers.tobytes() + floating.tobytes())
""", ("",), modes=("i64", "bigint"))

    def test_runtime_choice_between_buffer_types(self):
        self.exercise("""from array import array
value = int(input())
suffix = array('B', [65]) if value < 0 else array('h', [66]) if value else b'C'
data = bytearray(b'D')
alias = data
copy = data + suffix
data += suffix
print(data, copy, alias, data is alias, data is copy)
""", ("-1\n", "0\n", "1\n"), modes=("i64", "bigint"))


if __name__ == '__main__':
    unittest.main()
