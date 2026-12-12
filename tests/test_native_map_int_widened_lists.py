"""list(map(int, words)) whose element type later widens (#620)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''b = list(map(int, "3 4".split()))
for i in range(1):
    b[0] -= max(1, 2**i)
print(b)
c = list(map(int, input().split()))
c[1] = c[1] / 4
print(c, sum(c))
'''


class MapIntWidenedListTests(unittest.TestCase):
    def test_widened_elements(self):
        compare(self, VALUES, '5 6\n', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
