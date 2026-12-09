"""Dictionary and set keys mixing equality families (numbers, str, bytes, None, tuples of different lengths)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3\n', 'column = int(input())\nscores = {column: 2, (column, 0): 7}\nprint(scores[column], scores[column, 0])\n'),
    ('bigint', '3\n', 'column = int(input())\nscores = {column: 2, (column, 0): 7}\nprint(scores[column], scores[column, 0])\n'),
    ('i64', '3\n', 'column = int(input())\nscores = {(column,): 2, (column, 0): 7}\nprint(scores[column,], scores[column, 0])\n'),
    ('bigint', '3\n', 'column = int(input())\nscores = {(column,): 2, (column, 0): 7}\nprint(scores[column,], scores[column, 0])\n'),
    ('i64', '3\n', 'c = int(input())\nd = {c: "i", "k": "s", (c, 1): "t", (c,): "u", None: "n"}\nprint(d, len(d), d.get("k"), d.get(c * 1.0), (c, 1) in d, (c, 2) in d, "z" in d, None in d)\n'
                    'd[c + 1] = "j"\ndel d["k"]\nfor key, value in d.items():\n    print(key, value)\nprint(sorted(d.values()))\n'),
    ('i64', '3\n', 'c = int(input())\ns = {c, (c, c), "a", (c,), c + 1, "b"}\nprint(len(s), c in s, (c, c) in s, "a" in s, (c, 0) in s)\nprint(sorted(map(str, s)))\n'
                    't = {c, (c, c), (c,), c + 1, (1, 2, 3), -1, (c, -1)}\nprint(t)\nt.discard(c)\nt.add((5,))\nprint(t, t | {7, (7, 7)}, t & {(c,), -1})\n'
                    'from collections import Counter\nm = Counter([c, (c, 1), c, (c, 1), "x"])\nprint(m, m[c], m[(c, 1)], m["y"])\n'),
)


class MixedKeyFamilies(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
