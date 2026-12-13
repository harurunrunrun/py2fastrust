"""Iterator choices, itertools cursors kept across yields, stdin next() and merged stacks."""
import unittest

from test_native_exception_handlers import compare

SOURCE = '''from itertools import repeat, chain, islice, cycle, pairwise, accumulate
from heapq import merge
for i in range(2):
    print(list(j for j in (iter(range(3)) if i else reversed(range(3)))))
def runs():
    yield repeat(3, 2)
    yield repeat(5, 1)
print([list(run) for run in runs()])
def mixed(rows):
    for r in rows:
        yield chain(r, [0])
print([list(x) for x in mixed([[1], [2, 3]])])
def windows(xs):
    yield pairwise(xs)
    yield islice(cycle(xs), 5)
print([list(w) for w in windows([1, 2, 3])])
def low():
    for x in accumulate([3, 2], min):
        yield x
def high(xs):
    for x in accumulate(xs, max, initial=0):
        yield x * 2
def plain(xs):
    for x in accumulate(xs):
        yield x
print(list(low()), list(high([1, 5, 2])), list(plain([0.5, 1])))
def f(x): return list(x)
blocks = []
for i in range(2):
    points = [i]
    if blocks and blocks[-1][0]:
        points = list(merge(points, blocks.pop()[0]))
    blocks.append((points, f(points)))
print(blocks)
'''

STDIN = '''import sys
a, b = map(int, next(sys.stdin.buffer).split())
print(a, b)
print(repr(next(sys.stdin)), next(sys.stdin, "end"))
try:next(sys.stdin.buffer)
except StopIteration:print("stop")
'''


class NativeSuspendedCursorTests(unittest.TestCase):
    def test_cursors(self):
        compare(self, SOURCE, '', integers=('i64', 'bigint'))

    def test_stdin_next(self):
        compare(self, STDIN, '1 2\nhello\n', integers=('i64',))


if __name__ == '__main__':
    unittest.main()
