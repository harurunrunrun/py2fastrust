"""Value layouts with dunder-named calls, nested-scope reads and instance comparisons."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


SELECTED = {
    'dunder_named_method_calls': '''class Weight:
    def __init__(self, value=0):
        self.value = value % 97
    def __add__(self, other):
        return Weight(self.value + other.value)
    def __neg__(self):
        return Weight(-self.value)
    def __sub__(self, other):
        return self + other.__neg__()
a, b = Weight(5), Weight(40)
c = a.__add__(b).__sub__(Weight(3))
print(c.value, (a - b).value, b.__neg__().value)
''',
    'nested_scope_reads': '''class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y
    def norm(self):
        return abs(self.x) + abs(self.y)
def build(n):
    base = Point(n, -n)
    rows = [base for _ in range(3)]
    shifted = [Point(p.x + i, p.y) for i, p in enumerate(rows)]
    total = sum(p.norm() for p in shifted)
    read = lambda: base.x * 10
    return total, read(), rows[2].norm()
print(build(4), build(-2))
''',
    'identity_and_source_comparisons': '''class Tag:
    def __init__(self, value):
        self.value = value
class Money:
    def __init__(self, cents):
        self.cents = cents
    def __eq__(self, other):
        return self.cents == other.cents
    def __lt__(self, other):
        return self.cents < other.cents
first = Tag(1)
alias = first
other = Tag(1)
values = [first, other]
print(first is alias, first == alias, first != other, first is other, values[0] is first, values[1] != first)
x, y = Money(3), Money(3)
print(x == y, x != y, x is y, x < Money(4), Money(5) < y, sorted([Money(9), x, Money(1)])[1] is x)
''',
}

RETAINED = {
    'captured_then_written_fresh_instance': '''class Box:
    def __init__(self):
        self.value = 0
def run():
    item = Box()
    item.value = 3
    later = (item.value for _ in range(2))
    item.value = 8
    return list(later)
print(run())
''',
}


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeValueClassObserverTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_selected_layouts_match_cpython(self):
        for name, source in SELECTED.items():
            with self.subTest(name=name):
                result = transpile(source, TranspileOptions(integer='i64'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('type ClassHandle_0=ClassData_0;', result.rust_source)
                self.exercise(source, '')

    def test_written_captured_instances_keep_references(self):
        for name, source in RETAINED.items():
            with self.subTest(name=name):
                result = transpile(source, TranspileOptions(integer='i64'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertNotIn('type ClassHandle_0=ClassData_0;', result.rust_source)
                self.exercise(source, '')


if __name__ == '__main__':
    unittest.main()
