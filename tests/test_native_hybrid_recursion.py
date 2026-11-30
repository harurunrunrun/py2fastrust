"""Recursive methods of imported classes: direct Rust calls with a heap-future fallback."""
import shutil
import unittest
from unittest.mock import patch

from tests import test_native_class_binding_contexts as linked

LIBRARY = '''class Forest:
    def __init__(self, n):
        self.parent = list(range(n))
        self.children = [[] for _ in range(n)]
        for v in range(1, n):
            self.children[v - 1].append(v)
    def leader(self, a):
        if self.parent[a] == a:
            return a
        self.parent[a] = self.leader(self.parent[a])
        return self.parent[a]
    def merge(self, a, b):
        a, b = self.leader(a), self.leader(b)
        if a != b:
            self.parent[b] = a
        return a != b
    def depth(self, v):
        best = 0
        for child in self.children[v]:
            best = max(best, self.depth(child) + 1)
        return best
    def ping(self, k):
        if k == 0:
            raise ValueError("bottom of " + str(len(self.parent)))
        return self.pong(k - 1)
    def pong(self, k):
        return self.ping(k)
'''

CASES = {
    'shallow_and_mutual_recursion': [{
        'main.py': '''from forest import Forest
f = Forest(1000)
merged = 0
for i in range(1, 1000):
    merged += f.merge(i // 2, i)
print(merged, f.leader(999), f.depth(990))
try:
    f.ping(7)
except ValueError as error:
    print("caught", error)
f.ping(4)
''', 'forest.py': LIBRARY}, ['']],
    'deep_recursion_and_limits': [{
        'main.py': '''import sys
from forest import Forest
small = Forest(3000)
try:
    small.depth(0)
except RecursionError:
    print("limit reached")
sys.setrecursionlimit(250000)
big = Forest(100000)
print(big.depth(0))
try:
    big.ping(40000)
except ValueError as error:
    print("caught", error)
print(Forest(5).depth(0))
''', 'forest.py': LIBRARY}, ['']],
}


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeHybridRecursionTests(unittest.TestCase):
    def exercise(self, name):
        with patch.dict(linked.CASES, {name: CASES[name]}):
            linked.ClassBindingContextExecution.exercise(self, name)

    def test_shallow_and_mutual_recursion(self):
        self.exercise('shallow_and_mutual_recursion')

    def test_deep_recursion_and_limits(self):
        self.exercise('deep_recursion_and_limits')


if __name__ == '__main__':
    unittest.main()
