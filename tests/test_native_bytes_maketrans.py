"""Binary translation tables are generated from native byte buffers."""
import unittest

from test_native_exception_handlers import compare


class BytesMaketransTests(unittest.TestCase):
    def test_table_and_receiver_forms(self):
        compare(self, '''print(bytes.maketrans(b"A", b"B")[65])
print(bytes.maketrans(b"a\\x00a", b"x\\xffz")[:2])
print(b"aAzz".translate(b"".maketrans(b"az", b"xy")))
before = bytearray(b"ab")
after = bytearray(b"cd")
print(type(bytearray.maketrans(before, after)).__name__)
print(b"abcdefgh".translate(before.maketrans(before, after)))
identity = bytes.maketrans(b"", b"")
print(len(identity), identity[0], identity[42], identity[-1])
''', '')

    def test_validation_and_argument_order(self):
        compare(self, '''def mark(value):
    print(value)
    return value

try:
    bytes.maketrans(b"", b"x")
except ValueError as error:
    print(error)
try:
    bytes.maketrans(mark(1), mark("x"))
except TypeError as error:
    print(error)
try:
    b"".maketrans(mark(2))
except TypeError as error:
    print(error)
try:
    bytearray.maketrans(first=mark(3), second=mark(4))
except TypeError as error:
    print(error)
''', '')
