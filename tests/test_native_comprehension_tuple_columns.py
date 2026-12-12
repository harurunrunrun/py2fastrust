"""Class-frame comprehensions over runtime-length tuples (#604)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''points = [(1, 2), (3, 4)]
u, v = zip(*points)
print([[x] for x in v])
print([a * b for a in u for b in v], {x: x for x in u}, sum(x for x in v))
rows = [tuple(range(k)) for k in range(4)]
print([[y + 1 for y in row] for row in rows])
'''


class ComprehensionTupleColumnTests(unittest.TestCase):
    def test_zip_columns(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
