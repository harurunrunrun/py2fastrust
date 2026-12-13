"""Builtin methods and operator functions used as values (slot wrappers, descriptors, selectors)."""
import unittest

from test_native_exception_handlers import compare

SOURCE = '''from functools import partial, reduce
from operator import getitem, methodcaller, ne, lt, le, eq, gt, ge, is_, is_not, contains
import operator
combine = int.__add__
print(combine(2, 3), [f(7, 3) for f in (int.__add__, int.__sub__, int.__rsub__, bool.__mul__)])
print(int.__add__, int.__add__ is int.__add__, int.__add__ == int.__sub__, type(int.__add__).__name__)
print(reduce(int.__mul__, [1, 2, 3, 4]))
try:print(combine(1))
except TypeError as e:print(e)
try:print(combine())
except TypeError as e:print(e)
print(list(map(bytes.split, [b"1 2", b"3 4"])), list(map(str.split, ["a b", " c  d "])), list(map(str.rsplit, ["x y"])))
split = str.split
print(split("p,q", ","), split("a b c", None, 1), "k l".split())
print(methodcaller("bit_count")(7), list(map(methodcaller("bit_length"), [1, 255])), methodcaller("__add__", 3)(4))
print(methodcaller("split")("a b"), methodcaller("isdigit")("12"), methodcaller("find", "c")("abc"))
print(sorted([5, 3, 8], key=methodcaller("bit_count")))
def one(): return 1
print([one()].__getitem__(0), [one(), one() + 1].__getitem__(1), max(range(2), key=[one(), 0].__getitem__))
g = {1: 2}
has = g.__contains__
g[5] = 0
print(has(1), has(5), has(3), list(filter(has, [1, 2, 5])), g.__contains__(1))
try:print(has([1]))
except TypeError as e:print(e)
print(ne(1, 2), lt(1, 2), le(2, 2), eq("a", "a"), gt(1.5, 2), ge((1, 2), (1, 1)), is_(None, None), is_not(1, None), contains([1, 2], 2))
print(operator.ne(3, 3))
try:print(lt(1, "a"))
except TypeError as e:print(e)
scores = [7, 2]
f = partial(getitem, scores)
scores.append(9)
d = {1: "a"}
h = partial(getitem, d)
d[2] = "b"
def total(xs, k): return sum(xs) * k
print(f(1), f(2), h(2), partial(total, scores)(2))
'''


class NativeBuiltinMethodValueTests(unittest.TestCase):
    def test_method_values(self):
        compare(self, SOURCE, '', integers=('i64', 'bigint'))


if __name__ == '__main__':
    unittest.main()
