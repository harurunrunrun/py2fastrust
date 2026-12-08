"""Retained ranges: len, integer membership/count/index, fields, display and equality."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '1\n', 'n = int(input())\nr = range(3, 9 + n, 2)\nprint(len(r), len(range(4)), len(range(0)), len(range(10, 0, -3)))\nprint(7 in r, 8 in r, 2 in r, n in range(n, n + 1), True in range(2), 5 not in r)\nprint(r.count(7), r.count(8), r.index(7), range(10, 0, -3).index(4))\ntry:\n    print(r.index(8))\nexcept ValueError as error:\n    print(str(error))\nprint(r.start, r.stop, r.step, range(n).start)\nprint(r, str(range(1, n)), [range(n, 0, -1)], repr(range(2, 3)))\nprint(r == range(3, 8 + n, 2), range(0) == range(5, 5), range(1, 2, 5) == range(1, 3, 7), r != r, r == [3])\nbig = range(10 ** 18)\nprint(len(big), (10 ** 18 - 1) in big)\n'),
    ('bigint', '2\n', 'n = int(input())\nr = range(3, 9 + n, 2)\nprint(len(r), len(range(4)), len(range(0)), len(range(10, 0, -3)))\nprint(7 in r, 8 in r, 2 in r, n in range(n, n + 1), True in range(2), 5 not in r)\nprint(r.count(7), r.count(8), r.index(7), range(10, 0, -3).index(4))\ntry:\n    print(r.index(8))\nexcept ValueError as error:\n    print(str(error))\nprint(r.start, r.stop, r.step, range(n).start)\nprint(r, str(range(1, n)), [range(n, 0, -1)], repr(range(2, 3)))\nprint(r == range(3, 8 + n, 2), range(0) == range(5, 5), range(1, 2, 5) == range(1, 3, 7), r != r, r == [3])\nbig = range(10 ** 18)\nprint(len(big), (10 ** 18 - 1) in big)\n'),
    ('bigint', '', 'r = range(10**40)\ntry:\n    print(len(r))\nexcept OverflowError as error:\n    print("too large", str(error))\nprint(10**39 in r, r.index(5))\n'),
    ('bigint', '', 'r = range(4)\ntry:\n    print(len(r))\nexcept OverflowError:\n    print("too large")\n'),
    ('i64', '', 'r = range(4)\ntry:\n    print(len(r))\nexcept OverflowError:\n    print("too large")\n'),
    ('bigint', '', 'r = range(10**40)\ntry:\n    print(len(r))\nexcept OverflowError:\n    print("too large")\n'),
    ('bigint', '', 'r=range(3,9,2)\ntry:\n    print(7 in r)\nexcept ValueError:\n    print("missing")\n'),
    ('i64', '', 'r=range(3,9,2)\ntry:\n    print(7 in r)\nexcept ValueError:\n    print("missing")\n'),
    ('bigint', '', 'r=range(3,9,2)\ntry:\n    print(r.count(7))\nexcept ValueError:\n    print("missing")\n'),
    ('i64', '', 'r=range(3,9,2)\ntry:\n    print(r.count(7))\nexcept ValueError:\n    print("missing")\n'),
    ('bigint', '', 'r=range(3,9,2)\ntry:\n    print(r.index(7))\nexcept ValueError:\n    print("missing")\n'),
    ('i64', '', 'r=range(3,9,2)\ntry:\n    print(r.index(7))\nexcept ValueError:\n    print("missing")\n'),
    ('bigint', '', 'r=range(3,9,2)\ntry:\n    print(r.start,r.stop,r.step)\nexcept ValueError:\n    print("missing")\n'),
    ('i64', '', 'r=range(3,9,2)\ntry:\n    print(r.start,r.stop,r.step)\nexcept ValueError:\n    print("missing")\n'),
    ('bigint', '', 'r=range(3,9,2)\ntry:\n    print(r.stop)\nexcept ValueError:\n    pass\n'),
    ('i64', '', 'r=range(3,9,2)\ntry:\n    print(r.stop)\nexcept ValueError:\n    pass\n'),
    ('bigint', '', 'r=range(3,9,2)\ntry:\n    print(r.step)\nexcept ValueError:\n    pass\n'),
    ('i64', '', 'r=range(3,9,2)\ntry:\n    print(r.step)\nexcept ValueError:\n    pass\n'),
    ('bigint', '', 'r=range(3,9,2)\ntry:\n    print(r)\nexcept ValueError:\n    print("missing")\n'),
    ('i64', '', 'r=range(3,9,2)\ntry:\n    print(r)\nexcept ValueError:\n    print("missing")\n'),
    ('bigint', '', 'r=range(3,9,2)\ntry:\n    print(str(r))\nexcept ValueError:\n    print("missing")\n'),
    ('i64', '', 'r=range(3,9,2)\ntry:\n    print(str(r))\nexcept ValueError:\n    print("missing")\n'),
    ('bigint', '', 'r=range(3,9,2)\ntry:\n    print(r==range(3,8,2))\nexcept ValueError:\n    print("missing")\n'),
    ('i64', '', 'r=range(3,9,2)\ntry:\n    print(r==range(3,8,2))\nexcept ValueError:\n    print("missing")\n'),
)


class RangeProtocols(unittest.TestCase):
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
