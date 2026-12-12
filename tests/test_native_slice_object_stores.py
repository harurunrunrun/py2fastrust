"""List stores through a stored slice object (#611)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''a = [1, 3, 4]
s = slice(0, 2)
a[s] = [min(y, 2) for y in a[s]]
print(a)
b = list(range(6))
t = slice(None, None, 2)
b[t] = [9, 9, 9]
print(b)
u = slice(1, None)
b[u] = []
print(b)
try:
    b[slice(0, 1, 2)] = [5, 6]
except ValueError as e:
    print(e)
c = [0] * 5
for k in range(3):
    c[slice(k, k + 2)] = (k, k)
print(c)
'''


class SliceObjectStoreTests(unittest.TestCase):
    def test_slice_object_stores(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
