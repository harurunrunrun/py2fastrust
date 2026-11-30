"""obj.field[i] op= scalar on an embedded integer list updates under one borrow."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


FENWICK = '''class Fenwick:
    def __init__(self, n):
        self.n = n
        self.tree = [0] * (n + 1)
    def add(self, i, x):
        i += 1
        while i <= self.n:
            self.tree[i] += x
            i += i & -i
    def prefix(self, i):
        result = 0
        while i:
            result += self.tree[i]
            i -= i & -i
        return result
    def scale(self, i, k, d):
        self.tree[i] *= k
        self.tree[-1] -= k * 2 + 1
        self.tree[i] //= d
        self.tree[i] ^= k
        return self.tree[i], self.tree[-1]
    def snapshot(self):
        return [self.tree[i] for i in range(len(self.tree))]
tree = Fenwick(10)
for i in range(10):
    tree.add(i, i * i - 7)
print([tree.prefix(i) for i in range(11)])
print(tree.scale(3, -5, 4), tree.snapshot())
for args in ((20, 1, 1), (-20, 1, 1)):
    try:
        tree.scale(*args)
    except IndexError as error:
        print("IndexError", error, tree.snapshot())
try:
    tree.scale(2, 3, 0)
except ZeroDivisionError as error:
    print("ZeroDivisionError", error, tree.snapshot())
class Lazy:
    def fill(self):
        self.data = [1, 2, 3]
    def bump(self, i, x):
        self.data[i] += x
        return self.data[i]
lazy = Lazy()
try:
    lazy.bump(0, 1)
except AttributeError as error:
    print("AttributeError", error)
lazy.fill()
print(lazy.bump(-1, 40), lazy.bump(0, -1), lazy.bump(1, 0))
'''


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeOwnedListUpdateTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_updates_and_errors_match_cpython(self):
        self.exercise(FENWICK)

    def test_update_borrows_the_object_once(self):
        result = transpile(FENWICK, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        # tree[i] += x no longer reads and writes the field through two helpers.
        self.assertRegex(result.rust_source, r'=class_temp_\d+\.borrow_mut\(\);let class_temp_\d+=native_at\(\{let class_temp_\d+=')
        self.assertIn('fn class_owned_field_0_0_get', result.rust_source)
        self.assertNotRegex(result.rust_source, r'fn class_owned_field_\d+_\d+_set')


if __name__ == '__main__':
    unittest.main()
