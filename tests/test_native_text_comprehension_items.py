"""Comprehensions over an exact str iterate its characters directly; [x] * n fills in place."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


PROGRAM = '''class Box:
    pass
box = Box()
bits = "0010110111"
present = [int(c) for c in bits.strip()]
pairs = [c + d for c in "ab" for d in bits[:3]]
upper = [c.upper() for c in "mixed Case" if c != " "]
print(present, sum(present), pairs, upper, [c for c in ""])
try:
    print([int(c) for c in "12x4"])
except ValueError as error:
    print("ValueError", error)
zeros = [0] * 5
shared = [[1]] * 3
shared[0].append(2)
print(zeros, [7] * 0, [7] * -2, shared, ["s"] * 3, [1, 2] * 2)
'''


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeTextComprehensionItemTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_program_matches_cpython(self):
        self.exercise(PROGRAM)

    def test_text_items_need_no_iterator_state(self):
        source = 'class Box:\n    pass\nb = Box()\ntext = input()\nprint([int(c) for c in text])\n'
        result = transpile(source, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertIn('.as_bytes().iter();', result.rust_source)
        self.assertNotIn('ClassIteratorState_', result.rust_source)


if __name__ == '__main__':
    unittest.main()
