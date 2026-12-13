"""`for x in name[::-1]` over a nonescaping local list reads it backwards in place."""
import unittest

from test_native_exception_handlers import compare

SOURCE = '''class P:
    def __init__(self, x, y):
        self.x = x
        self.y = y
    def __sub__(self, other):
        return P(self.x - other.x, self.y - other.y)

def strip(points, limit):
    bs = []
    best = None
    for cp in points:
        for bp in bs[::-1]:
            d = cp - bp
            if d.y * d.y >= limit:
                break
            if best is None or d.x * d.x + d.y * d.y < best:
                best = d.x * d.x + d.y * d.y
        bs.append(cp)
    return best, len(bs)

def grows(values):
    bs = [0]
    for v in values:
        for b in bs[::-1]:
            bs.append(b + v)
            if len(bs) > 12:
                break
    return bs

def aliased(values):
    bs = []
    other = bs
    for v in values:
        for b in bs[::-1]:
            other.append(b * 10)
            break
        bs.append(v)
    return bs

def unbound(flag):
    if flag:
        bs = [1, 2]
    for b in bs[::-1]:
        print(b)

def stepped(values):
    bs = list(values)
    out = []
    for b in bs[::-2]:
        out.append(b)
    for b in bs[1:][::-1]:
        out.append(b)
    for i, b in enumerate(bs[::-1]):
        out.append(i * b)
    return out

print(strip([P(0, 0), P(1, 3), P(2, 1), P(5, 2), P(6, 6)], 10))
print(grows([1, 2, 3]))
print(aliased([1, 2, 3]))
print(stepped([4, 5, 6, 7]))
empty = []
for x in empty[::-1]:
    print(x)
else:
    print("empty done")
unbound(True)
unbound(False)
'''


class NativeReverseSliceLoopTests(unittest.TestCase):
    def test_reverse_slice_loops(self):
        compare(self, SOURCE, '', integers=('i64', 'bigint'))


if __name__ == '__main__':
    unittest.main()
