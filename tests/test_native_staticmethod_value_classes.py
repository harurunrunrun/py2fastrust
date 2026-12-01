"""A value class whose instances reach a staticmethod stays a value class:
calling the static function is an ordinary call without a descriptor object."""
import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from tests import test_native_classes as _classes


SOURCE = '''class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y
    def __sub__(self, other):
        return Point(self.x - other.x, self.y - other.y)
    def cross(self, other):
        return self.x * other.y - self.y * other.x
class Hull:
    @staticmethod
    def turn(a, b, c):
        return (b - a).cross(c - a)
    def count(self, points):
        total = 0
        for i in range(len(points) - 2):
            if Hull.turn(points[i], points[i + 1], points[i + 2]) > 0:
                total += 1
        return total
points = [Point(i, (i * i) % 7) for i in range(12)]
print(Hull().count(points), Hull.turn(points[0], points[1], points[2]))
'''


class StaticmethodValueClasses(unittest.TestCase):
    def test_point_is_a_value_class(self):
        result = transpile(SOURCE, TranspileOptions(integer='i64', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertRegex(result.rust_source, r'class_definition:ClassValueMetadata_\d+')

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_matches_cpython(self):
        _classes.NativeClassTests.compare(self, SOURCE)

    compile = _classes.NativeClassTests.compile


if __name__ == '__main__':
    unittest.main()
