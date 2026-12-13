"""sum/math.sumprod/math.dist and int bit methods over tuple, optional, mixed and union shapes."""
import unittest

from test_native_exception_handlers import compare

SOURCE = '''from math import sumprod, dist
pairs = [(1, 2), (3, 4)]
print(sum(pairs, ()), sum([], ()), sum([(5,)], (0,)), sum(((1,), (2, 3)), ()))
print(sum([tuple(range(k)) for k in range(4)], ()))
try:print(sum([1], ()))
except TypeError as e:print(e)
print(sum((1.0,)), sum((1.5, 2.25)), sum((1, 2)), sum((True, 2)))
d = {1: 3}
print(sum([d.get(1)]), sum([d.get(1), d.get(1)], 10), sum(d.get(k) for k in [1, 1]))
for keys in ([2], [1, 5]):
    try:print(sum(d.get(k) for k in keys))
    except TypeError as e:print(e)
for n in range(3):
    print((2**n).bit_count(), (3**n).bit_length())
for n in (-1, 2):
    try:print((2**n).bit_count())
    except AttributeError as e:print(e)
print(sumprod([1, 2.0], [1, 1]), sumprod([3, 2.5, 4], [2, 2, 1]), sumprod([3, 4, 2.5], [2, 1, 2]))
print(sumprod([1e308, 1e308, 3], [10.0, 10.0, 1]), sumprod([0.1, 0.2, 0.3, 7], [1, 1, 1, 1]), sumprod([1, 2.0, 5], [7, 3, 2]))
class Cloud:
    def __init__(self):
        self.xy = {(1, 2)}
    def query(self):
        return max(sumprod(u, (3, 4)) for u in self.xy)
print(Cloud().query())
print(dist((0, 0), tuple([3, 4])), dist([1.5, 2], (0, 0)), dist(tuple(range(3)), tuple(range(1, 4))))
try:print(dist(tuple([1]), (1, 2)))
except ValueError as e:print(e)
'''


class NativeReductionShapeTests(unittest.TestCase):
    def test_reductions(self):
        compare(self, SOURCE, '', integers=('i64', 'bigint'))


if __name__ == '__main__':
    unittest.main()
