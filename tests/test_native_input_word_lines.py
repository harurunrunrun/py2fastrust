"""Lines from input() that are only split into integers are parsed in place."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


PROGRAM = '''class Box:
    pass
box = Box()
q = int(input())
total = 0
for _ in range(q):
    t, a, b = map(int, input().split())
    total += t * a - b
print(total)
first, *rest = map(int, input().split())
print(first, rest)
values = list(map(int, input().split()))
print(values)
try:
    x, y = map(int, input().split())
except ValueError as error:
    print("ValueError", error)
try:
    x, y = map(int, input().split())
except ValueError as error:
    print("ValueError", error)
print(list(map(int, input().split(","))))
try:
    input()
except EOFError as error:
    print("EOFError", error)
'''

INPUT = '3\n1 2 3\n  4 5 6  \n7 8 9\n10 20 30 40\n-1 +2 3_0\n1 2 3\n1 x\n4, 5,6\n'


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeInputWordLineTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_program_matches_cpython(self):
        self.exercise(PROGRAM, [INPUT])

    def test_split_lines_are_not_copied_into_text_values(self):
        result = transpile(PROGRAM, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        source = result.rust_source
        # Lines split without arguments are read into one reused buffer.
        self.assertIn('native_at(class_read_line_view(&class_scope),7,', source)
        self.assertNotIn('NativeText::from(native_at(class_read_text(&class_scope,true,true),7,', source)
        # A line whose split has a separator argument is still a fresh String.
        self.assertIn('native_at(class_read_text(&class_scope,true,true),22,', source)


if __name__ == '__main__':
    unittest.main()
