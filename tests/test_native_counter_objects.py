"""Counter algebra keeps chosen count objects; accumulate binding texts follow CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from itertools import accumulate\ntry:\n    print(list(accumulate(iterble=[2])))\nexcept TypeError as e:\n    print(str(e))\ntry:\n    print(list(accumulate([2], None, 3, initial=4)))\nexcept TypeError as error:\n    print(str(error))\ntry:\n    print(list(accumulate([2], None, func=None)))\nexcept TypeError as error:\n    print(str(error))\nprint(list(accumulate([1, 2, 3], initial=4)))\n'),
    ('i64', '', 'from collections import Counter\na = Counter({1: True, 2: False})\nb = Counter({1: True, 2: True})\nprint(a & b, a | b, a + b, a - b, b - a)\nc = Counter({1: True})\nd = Counter({2: True})\nprint(c + d, c | d, c - d, +c, -Counter({3: -1}))\n'),
    ('bigint', '', 'from collections import Counter\na = Counter({1: True, 2: False})\nb = Counter({1: True, 2: True})\nprint(a & b, a | b, a + b, a - b, b - a)\nc = Counter({1: True})\nd = Counter({2: True})\nprint(c + d, c | d, c - d, +c, -Counter({3: -1}))\n'),
    ('i64', '2\n', 'from collections import Counter\nn = int(input())\na = Counter("abca" * n)\nb = Counter("bcd")\nprint(a & b, a | b, a + b, a - b, +a, -(b - a), a == b)\n'),
    ('bigint', '3\n', 'from collections import Counter\nn = int(input())\na = Counter("abca" * n)\nb = Counter("bcd")\nprint(a & b, a | b, a + b, a - b, +a, -(b - a), a == b)\n'),
)


class CounterObjects(unittest.TestCase):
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
