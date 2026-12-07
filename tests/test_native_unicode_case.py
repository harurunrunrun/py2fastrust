"""Unicode-mode lower/upper/title/capitalize/swapcase/casefold match CPython (full mappings, final sigma)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

# (source, stdin, expected stdout or None to ask CPython; atcoder imports are not installed for CPython)
CASES = [('words = ["Stra\\u00dfe", "\\u0130stanbul", "\\u03a3\\u0399\\u03a3\\u03a5\\u03a6\\u039f\\u03a3 \\u03a3", "\\u01c6ungla", "hello WORLD", "\\u1f80\\u0345x", "o\\u0301\\u03a3.", "\\u03a3", "a\\u03a3b", "\\ufb01ne \\u00df", "\\u2160\\u216a", ""]\nfor w in words:\n    print(ascii(w.lower()), ascii(w.upper()), ascii(w.title()), ascii(w.capitalize()), ascii(w.swapcase()), ascii(w.casefold()))\nprint(input().upper())\n', 'straße\n', None), ('alphabet = "aZ\\u03a3\\u03c3\\u0345\\u0301 .\'\\u00df\\u0130\\u01c5\\u1f88\\ufb03\\u10a0\\u2c00x1\\u00b7\\u05d0\\U0001e900\\u0149"\nstate = 12345\nout = 0\nfor n in range(3000):\n    chars = []\n    for k in range(state % 7 + 1):\n        state = (state * 1103515245 + 12345) % 2147483648\n        chars.append(alphabet[state % len(alphabet)])\n    w = "".join(chars)\n    r = (w.lower(), w.upper(), w.title(), w.capitalize(), w.swapcase(), w.casefold())\n    if n % 300 == 0:\n        print(ascii(r))\n    for part in r:\n        out = (out * 131 + sum(ord(c) for c in part) + len(part)) % 1000000007\nprint(out)\n', '', None)]


class UnicodeCase(unittest.TestCase):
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
