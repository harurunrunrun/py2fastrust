"""Native reads across dictionary and sequence alternatives follow CPython."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


MIXED_RESULT = """
dense = [[7]]
sparse = {0: [8]}
select_dense = bool(int(input()))

def receiver():
    print("receiver")
    return dense if select_dense else sparse

def index():
    print("index")
    return 0

row = receiver()[index()]
row.append(3)
print(row, dense, sparse)
"""

MIXED_KEY = """
receiver = [7] if int(input()) else {0: "zero", "key": "text"}
choice = int(input())
if choice == 0:
    key = 0
elif choice == 1:
    key = "key"
elif choice == 2:
    key = []
else:
    key = 11
try:
    print(receiver[key])
except (TypeError, KeyError, IndexError) as error:
    print(str(error))
"""

MISSING_DEFAULT = """
from collections import defaultdict

def create_row():
    print("factory")
    return [12]

dense = [[7]]
sparse = defaultdict(create_row)
receiver = dense if int(input()) else sparse
index = int(input())
try:
    receiver[index].append(9)
except IndexError as error:
    print(str(error))
print(dense, list(sparse.items()))
"""


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class MixedMappingReads(unittest.TestCase):
    def assert_native_matches(self, source, inputs):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            rust_file = directory / "program.rs"
            executable = directory / "program"
            for integer in ("i64", "bigint"):
                options = TranspileOptions(integer=integer, license="none", compact=False)
                result = transpile(source, options)
                self.assertTrue(result.success, result.diagnostics)
                rust_file.write_text(result.rust_source, encoding="utf-8")
                built = subprocess.run(
                    ["rustc", "--edition=2021", "-O", rust_file, "-o", executable],
                    capture_output=True, text=True, timeout=180,
                )
                self.assertEqual(built.returncode, 0, built.stderr)
                for stdin in inputs:
                    with self.subTest(integer=integer, stdin=stdin):
                        expected = subprocess.run(
                            [sys.executable, "-c", source],
                            input=stdin, capture_output=True, text=True, timeout=15,
                        )
                        actual = subprocess.run(
                            [executable], input=stdin, capture_output=True, text=True, timeout=15,
                        )
                        self.assertEqual(
                            (actual.returncode, actual.stdout, actual.stderr),
                            (expected.returncode, expected.stdout, expected.stderr),
                        )

    def test_mutable_rows_retain_aliases_and_evaluation_order(self):
        self.assert_native_matches(MIXED_RESULT, ("0\n", "1\n"))

    def test_branch_specific_key_and_index_errors(self):
        inputs = tuple(f"{receiver}\n{key}\n" for receiver in range(2) for key in range(4))
        self.assert_native_matches(MIXED_KEY, inputs)

    def test_defaultdict_factory_runs_only_for_selected_mapping(self):
        self.assert_native_matches(MISSING_DEFAULT, ("0\n11\n", "1\n0\n", "1\n11\n"))
