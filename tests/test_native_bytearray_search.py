"""bytearray.find/rfind/index/rindex share the bytes search (#606)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''tiles = bytearray([3, 0, 2])
print(tiles.index(0))
print(tiles.index(2, 1), tiles.find(9), tiles.rfind(b"\\x02"), tiles.rindex(3), tiles.find(0, 2))
tiles[1] = 7
print(tiles.find(7), tiles.find(bytearray(b"\\x07\\x02")))
try:
    tiles.index(9)
except ValueError as e:
    print(e)
try:
    tiles.index(256)
except ValueError as e:
    print(e)
'''

MISSING = '''grid = bytearray(b"..#")
print(grid.index(ord("#")))
print(grid.index(ord("x")))
'''


class BytearraySearchTests(unittest.TestCase):
    def test_search_methods(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))

    def test_index_not_found(self):
        compare(self, MISSING, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
