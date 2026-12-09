"""List count, index, remove, membership and equality whose items call a source __eq__."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


BASE = ('class Candidate:\n    def __init__(self, code):\n        self.code = code\n\n    def __eq__(self, other):\n'
        '        print("eq", self.code, other.code)\n        return self.code == other.code\n\n')

CASES = (
    ('i64', '', BASE + 'items = [Candidate(1)]\nprint(items.count(Candidate(1)))\nprint(items.index(Candidate(1)))\n'
                'print(Candidate(1) in items, Candidate(2) in items, Candidate(2) not in items)\n'
                'print(items == [Candidate(1)], items != [Candidate(1)], items == [Candidate(2)], items == [])\n'
                'items.append(Candidate(2))\nitems.remove(Candidate(1))\nprint(len(items), items[0].code)\n'
                'try:\n    items.remove(Candidate(5))\nexcept ValueError as error:\n    print(error)\n'
                'try:\n    items.index(Candidate(5))\nexcept ValueError as error:\n    print(error)\n'),
    ('bigint', '', BASE + 'a = Candidate(3)\nitems = [Candidate(1), a, Candidate(3), Candidate(1)]\n'
                   'print(items.count(a), items.index(a), items.index(Candidate(1), 1), items.index(Candidate(1), -2, 4), a in items)\n'
                   'print(items == items, items == list(items), [a] == [a])\n'),
    ('i64', '', 'grow = []\nclass Grow:\n    def __init__(self, code):\n        self.code = code\n    def __eq__(self, other):\n'
                '        if len(grow) < 4:\n            grow.append(Grow(9))\n        return False\n'
                'grow.extend([Grow(1), Grow(2)])\nprint(grow.count(Grow(0)), len(grow))\nprint(Grow(0) in grow, len(grow))\n'
                'class Never:\n    def __eq__(self, other):\n        return NotImplemented\n'
                'n = Never()\nvalues = [Never(), n]\nprint(values.count(n), values.count(Never()), n in values, values.index(n))\n'),
    ('bigint', '', 'items=[]\nclass Number:\n def __init__(self,value):self.value=value\n def __eq__(self,other):items.append(9);return self.value==other.value\n'
                   'left=[Number(3)]\nright=[Number(3)]\nprint(left==right,items)\n'),
)


class ListRichSearch(unittest.TestCase):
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
