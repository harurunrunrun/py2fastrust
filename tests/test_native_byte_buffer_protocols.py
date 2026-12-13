"""bytes/bytearray/memoryview buffer protocols: iterable construction, search, codecs and padding."""
import unittest

from test_native_exception_handlers import compare

SOURCE = '''print(bytes(x for x in range(65, 68)), bytes(map(int, "70 71".split())), bytes({}))
try:print(bytes(x for x in [65, 300]))
except ValueError as e:print(e)
print(b"BC" in b"ABCD", b"" in b"", b"DE" in b"ABCD", b"CB" not in b"ABCD", bytearray(b"CD") in b"ABCD")
print(bytearray("01?", "ascii"), bytearray("x", encoding="ascii", errors="strict"))
b = bytearray("h\\u00e9llo", "utf-8")
b[0] = 72
print(b)
try:print(bytearray("\\u00e9", "ascii"))
except UnicodeEncodeError as e:print(e)
row = bytearray(b"ab")
print(bytearray(b"A").ljust(3, b"."), row.rjust(4), row.center(6, bytearray(b"*")), row.zfill(3))
print(row.removeprefix(b"a"), row.removesuffix(b"x"), row.ljust(1))
w = row.ljust(4)
w[0] = 90
print(w, row)
try:print(row.ljust(5, b"--"))
except TypeError as e:print(e)
for v in memoryview(bytearray(b"A")):
    print(v)
buf = bytearray(b"xyz")
m = memoryview(buf)
buf[1] = 65
print(list(m), sum(m), [v + 1 for v in m])
m.release()
try:
    for v in m:print(v)
except ValueError as e:print(e)
data = bytearray(b"\\x01\\x02")
print(int.from_bytes(data, "little"))
data.append(255)
print(int.from_bytes(data, "big", signed=True), int.from_bytes(bytearray(), "big"))
'''


class NativeByteBufferProtocolTests(unittest.TestCase):
    def test_buffers(self):
        compare(self, SOURCE, '', integers=('i64', 'bigint'))


if __name__ == '__main__':
    unittest.main()
