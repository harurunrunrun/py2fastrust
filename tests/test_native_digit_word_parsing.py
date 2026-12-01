"""Plain digit words parse on a short path; every other spelling keeps int() rules."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


PROGRAM = '''values = list(map(int, input().split()))
print(values, len(values))
words = input().split()
print([int(word) for word in words])
for text in ("", "12a", "1__0", "_1", "1_", "--1", "+", "٣"):
    try:
        print(int(text))
    except ValueError as error:
        print("ValueError", error)
'''

INPUT = ('0 7 000123 999999999999999999 123456789012345678 9223372036854775807 '
         '+5 -0 -42 1_000 0_0\n 8\t 10_0 +0 -999999999999999999\n')


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeDigitWordParsingTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_spellings_match_cpython(self):
        self.exercise(PROGRAM, [INPUT])

    def test_fixed_parser_has_plain_digit_path(self):
        result = transpile(PROGRAM, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertIn('if !bytes.is_empty()&&bytes.len()<=18 {', result.rust_source)


if __name__ == '__main__':
    unittest.main()
