"""map(int, text) maps characters in class frames (#601)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''import random
rows = [list(map(int, s)) for s in ("12", "34")]
print(rows)
s = "905"
print(list(map(int, s)), list(map(int, "1 2".split())))
a, b = map(int, "78")
print(a + b)
c, d = map(int, input().split())
print(c * d)
grid = [list(map(int, input())) for _ in range(2)]
print(grid)
'''


class MapIntTextTests(unittest.TestCase):
    def test_digit_rows_with_an_import(self):
        compare(self, VALUES, '6 7\n123\n456\n', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
