"""Writable bytearray memoryviews share storage and pin its length."""

import shutil
import unittest

from tests import test_native_union_ordering as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class BytearrayMemoryViewTests(unittest.TestCase):
    setUpClass = classmethod(execution.NativeUnionOrderingTests.setUpClass.__func__)
    tearDownClass = classmethod(execution.NativeUnionOrderingTests.tearDownClass.__func__)
    compile = execution.NativeUnionOrderingTests.compile
    exercise = execution.NativeUnionOrderingTests.exercise

    def test_shared_byte_storage_and_released_alias(self):
        self.exercise("""data = bytearray(b'ab')
view = memoryview(object=data)
alias = view
view[-1] += 1
data[0] = 122
print(data[0], alias[0], data[-1], alias[-1], len(alias), view is alias)
alias.release()
try:
    print(view[0])
except ValueError as error:
    print(str(error))
data.append(100)
print(data)
""", ("",), modes=("i64", "bigint"))

    def test_independent_exports_and_resize_order(self):
        self.exercise("""data = bytearray(b'ab')
first = memoryview(data)
second = memoryview(data)
first.release()
try:
    data.append(334)
except ValueError as error:
    print(str(error))
try:
    data.resize(3)
except BufferError as error:
    print(str(error))
data[:] = b'xy'
del data[1:1]
try:
    del data[1]
except BufferError as error:
    print(str(error))
print(second[0], second[1])
del second
data += b'z'
print(data)
""", ("",), modes=("i64", "bigint"))

    def test_index_errors_and_automatic_release(self):
        self.exercise("""def run(data):
    view = memoryview(data)
    try:
        view[100] = 999
    except IndexError as error:
        print(str(error))
    try:
        view[0] = 999
    except ValueError as error:
        print(str(error))
    try:
        data.clear()
    except BufferError as error:
        print(str(error))
    view[0] = 255

data = bytearray(b'ab')
run(data)
print(data)
data.clear()
print(data)
""", ("",), modes=("i64", "bigint"))


if __name__ == '__main__':
    unittest.main()
