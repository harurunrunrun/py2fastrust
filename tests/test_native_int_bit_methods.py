"""Integer bit methods preserve their captured values and descriptor binding."""
import unittest

from test_native_exception_handlers import compare


class NativeIntBitMethodTests(unittest.TestCase):
    def test_bound_methods_and_builtin_descriptor_aliases(self):
        compare(self, '''from builtins import int as integer_type

value = -int(input())
count = value.bit_count
length = value.bit_length
value = 1
descriptor = integer_type.bit_count
print(count(), length(), descriptor(value), int.bit_length(-256))
print(bool.bit_count(True), bool.bit_length(256), bool.bit_count is descriptor)
print(callable(count), callable(descriptor))
print(type(count).__name__, type(descriptor).__name__, descriptor)
selected = count if value else length
print(selected())
''', '257\n')

    def test_descriptor_validates_receiver_before_extra_arguments(self):
        compare(self, '''def mark(value):
    print(value)
    return value

query = (-13).bit_length
descriptor = int.bit_count
try:
    descriptor(extra=mark(1))
except TypeError as error:
    print(error)
try:
    descriptor(mark("wrong"), extra=mark(2))
except TypeError as error:
    print(error)
try:
    descriptor(True, mark(3))
except TypeError as error:
    print(error)
try:
    query(extra=mark(4))
except TypeError as error:
    print(error)
try:
    query(mark(5), mark(6))
except TypeError as error:
    print(error)
try:
    (1).bit_length(mark(7))
except TypeError as error:
    print(error)
try:
    (1).bit_count(extra=mark(8))
except TypeError as error:
    print(error)
''', '', integers=('i64',))


if __name__ == '__main__':
    unittest.main()
