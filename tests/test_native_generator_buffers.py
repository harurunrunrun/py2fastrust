"""Owned typed buffers remain shared across source generator suspension."""
import unittest

from test_native_exception_handlers import compare


class NativeGeneratorBufferTests(unittest.TestCase):
    def test_mutations_remain_shared_with_generator_parameters(self):
        compare(self, '''from array import array

def colors(row):
    yield row[0]
    row[0] += 1
    yield row[0]
    yield row[0]

def contour(row):
    yield row[0]
    row[0] -= 1
    yield row[0]
    yield row[0]

row = bytearray(b"\\x03")
original = row
pixels = colors(row)
row = bytearray(b"\\x04")
original[0] = 5
print(next(pixels), original[0], row[0])
original[0] = 7
print(next(pixels), original[0])
original[0] = 10
print(next(pixels), original[0])

heights = array("h", [3])
profile = contour(heights)
heights[0] = -5
print(next(profile), heights[0])
heights[0] = -7
print(next(profile), heights[0])
heights[0] = -10
print(next(profile), heights[0])
''', '')

    def test_retained_buffer_cursors_read_live_elements(self):
        compare(self, '''from array import array

def colors(row):
    cursor = iter(row)
    yield next(cursor)
    yield next(cursor)

def contour(row):
    cursor = reversed(row)
    yield next(cursor)
    yield next(cursor)

row = bytearray(b"\\x03\\x04")
pixels = colors(row)
print(next(pixels))
row[1] = 11
print(next(pixels))

heights = array("h", [3, 4])
profile = contour(heights)
print(next(profile))
heights[0] = -11
print(next(profile))
''', '')


if __name__ == '__main__':
    unittest.main()
