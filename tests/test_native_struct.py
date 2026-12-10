"""Direct standard binary layouts match CPython byte sequences and records."""
import unittest

from test_native_exception_handlers import compare


class StructLayoutTests(unittest.TestCase):
    def test_explicit_byte_orders_padding_and_heterogeneous_fields(self):
        compare(self, '''import struct as wire
from struct import pack, unpack
data = pack("!Bh2x3s?", 255, -321, b"x", True)
print(data, wire.calcsize("!Bh2x3s?"))
print(unpack("!Bh2x3s?", bytearray(data)))
print(unpack("<2I", pack("<2I", 16777229, 65539)))
print(unpack("=H", b"\\x01\\x00"))
print(unpack(">0x", b""))
''', '')

    def test_range_length_and_arity_errors(self):
        compare(self, '''from struct import pack, unpack
try:
    pack(">B", 256)
except Exception as error:
    print(error)
try:
    unpack("<2h", b"abc")
except Exception as error:
    print(error)
try:
    pack(">hh", 1)
except Exception as error:
    print(error)
try:
    pack(">z", 1)
except Exception as error:
    print(error)
''', '')

    def test_full_unsigned_width_and_out_of_range(self):
        compare(self, '''from struct import pack, unpack
limit = int(input())
payload = pack("<Q", limit)
print(payload, unpack("<Q", payload))
try:
    pack("<Q", limit + 1)
except Exception as error:
    print(error)
''', '18446744073709551615\n', integers=('i128','bigint'))
