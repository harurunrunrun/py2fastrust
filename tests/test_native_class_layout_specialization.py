"""Independent native class layouts keep field and callback arguments correlated."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare
import test_native_uninhabited_list_loops as list_loop_tests


class NativeClassLayoutTests(unittest.TestCase):
    def test_acl_scalar_and_tuple_views_keep_separate_callbacks(self):
        list_loop_tests.UninhabitedListLoopTests.compare_acl(self, '''from atcoder.segtree import SegTree

def total(a, b):
    return a + b

def stats(a, b):
    return a[0] + b[0], a[1] + b[1]

x = 3
counts = SegTree(total, 0, [x, 1])
pairs = SegTree(stats, (0, 0), [(x, 1), (1, x)])
print(counts.all_prod(), pairs.all_prod())
counts.set(0, 4)
pairs.set(1, (5, 6))
print(counts.prod(0, 2), pairs.prod(0, 2))
''')

    def test_plain_source_class_uses_two_layouts_in_local_scope(self):
        compare(self, '''class Holder:
    def __init__(self, callback, value):
        self.callback = callback
        self.value = value

    def update(self, value):
        self.value = self.callback(self.value, value)
        return self.value

def add(x, y):
    return x + y

def merge(x, y):
    return x[0] + y[0], x[1] + y[1]

def main():
    a = Holder(add, 0)
    b = Holder(merge, (0, 0))
    print(a.update(1), b.update((2, 3)))
    print(a.update(5), b.update((6, 7)))

main()
''', '')

    def test_observed_class_and_bound_method_keep_canonical_layout(self):
        source = '''class Holder:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

a = Holder(1)
b = Holder(2)
f = a.get
print(type(a) is type(b), f(), b.get())
'''
        result = transpile(source, TranspileOptions(license='none', compact=False))
        self.assertTrue(result.success, result.diagnostics)
        self.assertEqual(result.rust_source.count('struct ClassData_'), 1)
        compare(self, source, '', integers=('i64',))


if __name__ == '__main__':
    unittest.main()
