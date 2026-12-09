"""Dictionary and set mutations report unhashable list keys at runtime."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


SOURCE = """
def mark(label, value):
    print(label)
    return value

mapping = {1: 5}
try:
    mark("mapping", mapping)[mark("key", [1])] = mark("value", 4)
except TypeError as error:
    print(str(error))
print(mapping)
mapping[2] = 8
print(mapping)

items = {1}
try:
    items.add(mark("element", [2]))
except TypeError as error:
    print(str(error))
print(sorted(items))
items.add(3)
print(sorted(items))
"""


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class UnhashableMutationTests(unittest.TestCase):
    def test_list_key_errors_preserve_evaluation_and_storage(self):
        expected = subprocess.run(
            [sys.executable, "-I", "-c", SOURCE],
            capture_output=True, text=True, check=True, timeout=60,
        )
        for integer in ("i64", "bigint"):
            with self.subTest(integer=integer), tempfile.TemporaryDirectory() as temporary:
                result = transpile(SOURCE, TranspileOptions(integer=integer, license="none"))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(temporary)
                (directory / "main.rs").write_text(result.rust_source)
                build = subprocess.run(
                    ["rustc", "--edition=2021", "-O", "main.rs", "-o", "main"],
                    cwd=directory, capture_output=True, text=True, timeout=180,
                )
                self.assertEqual(build.returncode, 0, build.stderr)
                actual = subprocess.run(
                    [str(directory / "main")], capture_output=True, text=True, timeout=60,
                )
                self.assertEqual((actual.returncode, actual.stdout, actual.stderr),
                                 (expected.returncode, expected.stdout, expected.stderr))
