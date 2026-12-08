"""PEP 584 dict merges: dict/defaultdict | and |=, default_factory from the defaultdict operand."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from collections import defaultdict\na=defaultdict(int,{1:3}) | {2:7}\nprint(list(a.items()),a[8])\n'),
    ('i64', '', 'a={1:3} | {2:7}\nprint(a)\nb=dict(a)\nb|={5:1}\nprint(b)\n'),
    ('i64', '4\n', "from collections import defaultdict\nn = int(input())\na = defaultdict(int, {1: 3}) | {2: 7}\nprint(list(a.items()), a[8], a)\nb = {5: n} | defaultdict(int, {5: 1, 6: 2})\nprint(b, b[9])\nc = defaultdict(str, {1: 'x'}) | defaultdict(int, {1: 'y'})\nprint(c, repr(c[4]))\nd = {1: 1, 2: 2}\nalias = d\nd |= {2: 20, 3: n}\nprint(d, alias is d)\ne = defaultdict(int)\ne |= {7: 1}\ne[8] += 2\nprint(e, {k: v for k, v in ({1: 1} | {1: 2, 0: 0}).items()})\nf = {1: 'a'} | {2: n}\nprint(f, list(f))\nd |= d\nprint(d)\n"),
    ('bigint', '5\n', "from collections import defaultdict\nn = int(input())\na = defaultdict(int, {1: 3}) | {2: 7}\nprint(list(a.items()), a[8], a)\nb = {5: n} | defaultdict(int, {5: 1, 6: 2})\nprint(b, b[9])\nc = defaultdict(str, {1: 'x'}) | defaultdict(int, {1: 'y'})\nprint(c, repr(c[4]))\nd = {1: 1, 2: 2}\nalias = d\nd |= {2: 20, 3: n}\nprint(d, alias is d)\ne = defaultdict(int)\ne |= {7: 1}\ne[8] += 2\nprint(e, {k: v for k, v in ({1: 1} | {1: 2, 0: 0}).items()})\nf = {1: 'a'} | {2: n}\nprint(f, list(f))\nd |= d\nprint(d)\n"),
    ('i64', '4\n', 'from collections import defaultdict\nn = int(input())\nb = {5: n} | defaultdict(int, {5: 1, 6: 2})\nprint(b, b[9])\nc = defaultdict(list, {5: [1]})\nd = {5: [n]} | c\nd[7].append(1)\nprint(d)\n'),
)


class DictMerge(unittest.TestCase):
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
