"""Sequence patterns on range subjects and on union subjects (per-alternative case chains)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "match range(2):\n    case [a,b]:print(a,b)\n    case _:print('missing')\n"),
    ('i64', '1\n', 'value=[3,7] if int(input()) else "no route"\nmatch value:\n    case [a,b]:print(a,b)\n    case _:print("skip")\n'),
    ('i64', '0\n', 'value=[3,7] if int(input()) else "no route"\nmatch value:\n    case [a,b]:print(a,b)\n    case _:print("skip")\n'),
    ('i64', '3\n', "n = int(input())\nfor subject in [range(n), range(1, 9, 3), range(5, 0, -2)]:\n    match subject:\n        case []:\n            print('empty')\n        case [x]:\n            print('one', x)\n        case [first, *middle, last]:\n            print('many', first, middle, last)\nchoice = (1, 2) if n > 2 else [n, n, n]\nmatch choice:\n    case [a, b]:\n        print('pair', a, b)\n    case [a, *rest]:\n        print('rest', a, rest)\n    case other:\n        print('other', other)\n"),
    ('bigint', '1\n', "n = int(input())\nfor subject in [range(n), range(1, 9, 3), range(5, 0, -2)]:\n    match subject:\n        case []:\n            print('empty')\n        case [x]:\n            print('one', x)\n        case [first, *middle, last]:\n            print('many', first, middle, last)\nchoice = (1, 2) if n > 2 else [n, n, n]\nmatch choice:\n    case [a, b]:\n        print('pair', a, b)\n    case [a, *rest]:\n        print('rest', a, rest)\n    case other:\n        print('other', other)\n"),
    ('i64', '0\n', "n = int(input())\nfor subject in [range(n), range(1, 9, 3), range(5, 0, -2)]:\n    match subject:\n        case []:\n            print('empty')\n        case [x]:\n            print('one', x)\n        case [first, *middle, last]:\n            print('many', first, middle, last)\nchoice = (1, 2) if n > 2 else [n, n, n]\nmatch choice:\n    case [a, b]:\n        print('pair', a, b)\n    case [a, *rest]:\n        print('rest', a, rest)\n    case other:\n        print('other', other)\n"),
)


class MatchRangeUnions(unittest.TestCase):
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
