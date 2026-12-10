"""Store ordinary unpacking results through typed dictionary subscripts."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = {
    "integer_keys": """\
table = {0: 2, 1: 3}
table[0], table[1] = (7, 8)
key = 0
key, table[key + 1] = (1, table[0])
print(table)
""",
    "typed_keys": """\
table = {('a', 0): 'a', ('b', 0): 'b'}
key = 'a'
key, (table[key, 0], table[key, 1]) = ('b', ('new b', 'c'))
print(table)
""",
    "effects": """\
def show(value):
    print(value)
    return value
table = {0: 1}
table[show(0)], table[show(2)] = (show(3), show(4))
print(table)
""",
}


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class DictionaryUnpackTargetsTests(unittest.TestCase):
    def test_ordered_stores(self):
        for case, source in CASES.items():
            expected = subprocess.run(
                [sys.executable, "-c", source], check=True, capture_output=True, timeout=20
            )
            for integer in ("i64", "bigint"):
                with self.subTest(case=case, integer=integer), tempfile.TemporaryDirectory() as temp:
                    result = transpile(source, TranspileOptions(license="none", integer=integer))
                    self.assertTrue(result.success, result.diagnostics)
                    path = Path(temp)
                    (path / "main.rs").write_text(result.rust_source)
                    built = subprocess.run(
                        ["rustc", "--edition=2021", "-O", "main.rs", "-o", "main"],
                        cwd=path, capture_output=True, text=True, timeout=120,
                    )
                    self.assertEqual(built.returncode, 0, built.stderr)
                    actual = subprocess.run(
                        [path / "main"], check=True, capture_output=True, timeout=20
                    )
                    self.assertEqual(actual.stdout, expected.stdout)
