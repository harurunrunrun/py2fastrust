"""Identity proofs for builtin text and byte objects."""

import shutil
import unittest

from tests import test_native_union_ordering as execution
from py2fastrust import transpile


ALIASES = """def owns_argument(text):
    renamed = text
    return renamed is text, renamed is not text

original = input()
other = original
packed = original.encode()
renamed_bytes = packed
again = renamed_bytes
try:
    print(other is original, again is packed)
    print(owns_argument(original), owns_argument(packed))
except TypeError as error:
    print(str(error))
"""

PRODUCERS = """left = input()
right = input()
left_bytes = left.encode()
right_bytes = right.encode()
reencoded = left.encode()
print(left is right, left is not right, left == right)
print(left_bytes is right_bytes, left_bytes is reencoded)
"""


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeTextIdentityTests(unittest.TestCase):
    setUpClass = classmethod(execution.NativeUnionOrderingTests.setUpClass.__func__)
    tearDownClass = classmethod(execution.NativeUnionOrderingTests.tearDownClass.__func__)
    compile = execution.NativeUnionOrderingTests.compile
    exercise = execution.NativeUnionOrderingTests.exercise

    def test_aliases_in_module_and_parameter_slots(self):
        self.exercise(ALIASES, ("A\n", "route\n"), modes=("i64", "bigint"))

    def test_separate_producers_keep_cpython_singleton_identity(self):
        self.exercise(
            PRODUCERS,
            ("\n\n", "A\nA\n", "A\nB\n", "route\nroute\n", "é\né\n", "ż\nż\n", "海\n海\n"),
            modes=("i64", "bigint"),
            string_mode="unicode",
        )


class TextIdentityBoundaryTests(unittest.TestCase):
    def test_value_equality_is_not_used_for_unproved_identity(self):
        result = transpile("text=input()\nprint(text.strip() is text)\n")
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 2)
        self.assertIn("comparison 'is'", result.diagnostics[0].message)
