"""Instance parameters used only for field access borrow their handle; list fields index in place."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


UNION_FIND = '''class UnionFind:
    def __init__(self, n):
        self.parent = [-1] * n
    def leader(self, a):
        if self.parent[a] < 0:
            return a
        self.parent[a] = self.leader(self.parent[a])
        return self.parent[a]
    def merge(self, a, b):
        x = self.leader(a)
        y = self.leader(b)
        if x == y:
            return x
        if -self.parent[x] < -self.parent[y]:
            x, y = y, x
        self.parent[x] += self.parent[y]
        self.parent[y] = x
        return x
    def same(self, a, b):
        return self.leader(a) == self.leader(b)
uf = UnionFind(2000)
for i in range(1999):
    uf.merge(i * 7 % 2000, (i * 13 + 5) % 2000)
print(sum(uf.same(i, 0) for i in range(2000)), uf.parent[uf.leader(3)], uf.leader(1999) == uf.leader(0))
'''

ESCAPES_AND_ERRORS = '''class Box:
    def __init__(self):
        self.items = [1, 2, 3]
    def swap(self):
        old = self.items
        self.items = [9, 8]
        return old[0] + self.items[1]
    def get(self, i):
        return self.items[i]
    def keep(self, registry):
        registry.append(self)
        return len(registry)
    def bump(self, i):
        self.items[i] += 10
        return self.items[i]
    def put(self, i, v):
        self.items[i] = v
        return self.items[i - 1]
b = Box()
print(b.get(-1), b.bump(0), b.put(1, 6), b.swap(), b.get(1))
print(b.keep([]), b.keep([b]))
try:
    b.get(5)
except IndexError as error:
    print("IndexError", error)
class Lazy:
    def fill(self):
        self.data = [4, 5]
    def first(self):
        return self.data[0]
lazy = Lazy()
try:
    lazy.first()
except AttributeError as error:
    print("AttributeError", error)
lazy.fill()
print(lazy.first())
first_item = lambda box, i: box.items[i]
print(first_item(b, 0), first_item(Box(), 2))
'''


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeBorrowedInstanceTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_programs_match_cpython(self):
        for source in (UNION_FIND, ESCAPES_AND_ERRORS):
            with self.subTest(source=source.splitlines()[0]):
                self.exercise(source)

    def test_recursive_methods_borrow_receivers(self):
        result = transpile(UNION_FIND, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        source = result.rust_source
        self.assertRegex(source, r'fn class_function_\d+_direct\(class_scope:&ClassScope ,class_argument_0:&ClassHandle_\d+')

    def test_escaping_receiver_stays_owned(self):
        result = transpile(ESCAPES_AND_ERRORS, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        # keep() stores self into a list, so its receiver must stay an owned handle.
        self.assertRegex(result.rust_source, r'class_argument_0:ClassHandle_\d+,class_argument_1:ClassList')
        # Indexing self.items reads the element through borrows, without a list handle clone.
        self.assertIn('fn class_item_', result.rust_source)
        self.assertIn('fn class_set_item_', result.rust_source)


if __name__ == '__main__':
    unittest.main()
