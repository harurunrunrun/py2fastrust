"""Docstrings, int-in-bytes membership and truthy splitlines keepends build cleanly and match CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

# (source, stdin, expected stdout or None to ask CPython; atcoder imports are not installed for CPython)
CASES = [('"""A map solver."""\nprint(0)\n', '65\n', None), ('def station():\n    """The first station."""\n    return 0\n\nprint(station())\n', '65\n', None), ("print(int(input()) in b'A7')\n", '65\n', None), ('print("島\\u2028川".splitlines("yes"))\n', '65\n', None), ('v = int(input())\nprint(v in b"A7", v not in b"A7", True in b"\\x01")\ntry:\n    print(300 in b"x")\nexcept ValueError as e:\n    print(e)\n', '65\n', None), ('for s in ["\\u754c", "", "a b", "a\\tb", "\\x7f", "\\xa0", "\\u2028", "x\\u0300", "\\U0001f600", "\\ufeff"]:\n    print(ascii(s), s.isprintable())\nprint(input().isprintable())\n', 'ab\n', None), ('print(sorted(range(3), key=lambda n: 0.5 - n))\n', '', None)]


class SmallBuiltinBehaviors(unittest.TestCase):
    def test_cases(self):
        for index, (source, stdin, expected) in enumerate(CASES):
            with self.subTest(index=index):
                if expected is None:
                    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60).stdout
                result = transpile(source, TranspileOptions(license='none', integer='i64', string_mode='unicode'))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory, capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    self.assertNotIn('warning', built.stderr, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected)


if __name__ == '__main__':
    unittest.main()
