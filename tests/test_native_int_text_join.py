"""str(int) writes digits directly; join appends proved str items without collecting them."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


BODY = '''values = [0, 7, -7, 10, -10, 123456789, -9223372036854775807 - 1, 9223372036854775807]
texts = []
for value in values:
    texts.append(str(value))
print("\\n".join(texts))
print(", ".join(str(value * 3) for value in range(-3, 4)))
print("".join([]), "-".join(["solo"]), "|".join(str(value) for value in []))
print(len(" ".join(texts)), str(-0), str(2 ** 40), [str(v) for v in (1, -1)])
'''

PLAIN = BODY
CLASSES = 'class Box:\n    pass\nbox = Box()\n' + BODY


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeIntTextJoinTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_programs_match_cpython(self):
        for source in (PLAIN, CLASSES):
            with self.subTest(classes=source is CLASSES):
                self.exercise(source)

    def test_fixed_width_text_and_join_paths(self):
        for source in (PLAIN, CLASSES):
            with self.subTest(classes=source is CLASSES):
                result = transpile(source, TranspileOptions(integer='i64'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('native_int_text(', result.rust_source)
                self.assertNotIn('native_text_join_push(', result.rust_source)


if __name__ == '__main__':
    unittest.main()
