"""Popping the last list element takes the direct path with unchanged errors."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


STACK = '''stack = [(0, 3)]
seen = []
while stack:
    value, depth = stack.pop()
    seen.append(value)
    if depth:
        for step in range(3):
            stack.append((value * 3 + step, depth - 1))
print(len(seen), sum(seen), seen[:5])
items = [4, 5, 6, 7]
print(items.pop(), items.pop(-1), items.pop(0), items.pop(-2), items)
print(items.pop(), items)
try:
    items.pop()
except IndexError as error:
    print("IndexError", error)
for index in (-1, 0):
    try:
        items.pop(index)
    except IndexError as error:
        print("IndexError", error)
items.append(9)
try:
    items.pop(-2)
except IndexError as error:
    print("IndexError", error)
'''


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeListPopEndTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_stack_pops_match_cpython(self):
        self.exercise(STACK)

    def test_last_element_uses_vec_pop(self):
        result = transpile(STACK, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertIn('if index==-1{return values.pop()', result.rust_source)


if __name__ == '__main__':
    unittest.main()
