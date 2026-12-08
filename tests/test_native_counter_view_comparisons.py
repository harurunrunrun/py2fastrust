"""Counter rich comparisons with implicit zero counts; dict view comparisons (set-like keys/items, identity values)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from collections import Counter\nprint(Counter({1:3,2:0})==Counter({1:3}))\n'),
    ('i64', '', 'from collections import Counter\nprint(Counter({1:-3})<Counter({1:0}))\n'),
    ('i64', '2\n', "from collections import Counter\nn = int(input())\na = Counter({1: 3, 2: 0})\nb = Counter({1: 3})\nc = Counter({1: -3})\nd = Counter({1: 0})\ne = Counter('abca' * n)\nf = Counter('abc' * n)\nprint(a == b, a != b, c < d, c <= d, c > d, d >= c, d > c, a < b, a <= b)\nprint(e == f, e > f, e >= f, f < e, Counter() == Counter({5: 0}), Counter() < Counter({5: 1}))\ne['z'] -= 1\nprint(e > f, e >= f, f <= e)\n"),
    ('bigint', '3\n', "from collections import Counter\nn = int(input())\na = Counter({1: 3, 2: 0})\nb = Counter({1: 3})\nc = Counter({1: -3})\nd = Counter({1: 0})\ne = Counter('abca' * n)\nf = Counter('abc' * n)\nprint(a == b, a != b, c < d, c <= d, c > d, d >= c, d > c, a < b, a <= b)\nprint(e == f, e > f, e >= f, f < e, Counter() == Counter({5: 0}), Counter() < Counter({5: 1}))\ne['z'] -= 1\nprint(e > f, e >= f, f <= e)\n"),
    ('i64', '', 'a={1:2}\nb={1:3}\nprint(a.keys()==b.keys())\n'),
    ('i64', '', 'a={1:2}\nb={1:2}\nprint(a.items()==b.items())\n'),
    ('i64', '', 'a={1:2}\nv=a.values()\nprint(v==v,v==a.values())\n'),
    ('i64', '2\n', 'n = int(input())\na = {1: 2, 3: 4}\nb = {3: 4, 1: n}\nprint(a.keys() == b.keys(), a.items() == b.items(), a.keys() != b.keys(), a.items() != b.items())\nc = {1: 0}\nprint(c.keys() < a.keys(), c.keys() <= a.keys(), a.keys() > c.keys(), a.keys() >= b.keys(), c.items() < a.items())\nv = a.values()\nprint(v == v, v == a.values(), v != a.values(), a.keys() == a.values())\ntry:\n    print(v < v)\nexcept TypeError as error:\n    print(str(error))\nprint({}.keys() == {}.keys(), {1: 1}.items() == {1: 1.0}.items())\n'),
    ('bigint', '4\n', 'n = int(input())\na = {1: 2, 3: 4}\nb = {3: 4, 1: n}\nprint(a.keys() == b.keys(), a.items() == b.items(), a.keys() != b.keys(), a.items() != b.items())\nc = {1: 0}\nprint(c.keys() < a.keys(), c.keys() <= a.keys(), a.keys() > c.keys(), a.keys() >= b.keys(), c.items() < a.items())\nv = a.values()\nprint(v == v, v == a.values(), v != a.values(), a.keys() == a.values())\ntry:\n    print(v < v)\nexcept TypeError as error:\n    print(str(error))\nprint({}.keys() == {}.keys(), {1: 1}.items() == {1: 1.0}.items())\n'),
)


class CounterViewComparisons(unittest.TestCase):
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
