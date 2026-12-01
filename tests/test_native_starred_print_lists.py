"""print(*values) and f(*values) over builtin lists avoid per-item copies and text."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


BODY = '''values = []
for i in range(12):
    values.append(i * i - 20)
print(*values)
print(*values, sep=",", end="!\\n")
print("head", *values[:3])
print(*[], sep="x")
def add(*parts):
    return sum(parts) + len(parts)
print(add(*values), add(1, *values), add(*values, 5))
names = ["a", "bc"]
print(*names, sep="-")
def grow():
    values.append(99)
    return 7
print(*values[-2:], grow(), len(values))
'''

PLAIN = BODY
CLASSES = 'class Box:\n    pass\nbox = Box()\n' + BODY


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeStarredPrintListTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_programs_match_cpython(self):
        for source in (PLAIN, CLASSES):
            with self.subTest(classes=source is CLASSES):
                self.exercise(source)

    def test_trailing_integer_list_is_not_copied(self):
        source = 'values = []\nfor i in range(5):\n    values.append(i)\nprint(*values)\n'
        result = transpile(source, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('ClassScope', result.rust_source)
        self.assertRegex(result.rust_source, r'let native_temp_\d+=&\(native_var_\d+\);')

    def test_class_print_formats_integers_into_output(self):
        result = transpile(CLASSES, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertRegex(result.rust_source, r'\.extend\(class_temp_\d+\.iter\(\)\.cloned\(\)\);')
        self.assertIn('.output,"{}",', result.rust_source)


if __name__ == '__main__':
    unittest.main()
