"""Catchable argument-binding TypeErrors of Counter methods, bisect functions and str/bytes partition/splitlines."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from collections import Counter\nc=Counter(a=2,b=1)\ntry:print(c.most_common(n=1,limit=2))\nexcept TypeError as e:print(str(e))\n'),
    ('bigint', '', 'from collections import Counter\nc=Counter(a=2,b=1)\ntry:print(c.total(1))\nexcept TypeError as e:print(str(e))\n'),
    ('i64', '', 'from bisect import bisect_left\ns=[0,4,9]\ntry:print(bisect_left(s,6,0,2,None))\nexcept TypeError as exc:print(str(exc))\n'),
    ('bigint', '', 'from bisect import insort_left\ns=[0,4,9]\ntry:print(insort_left(s,6,start=1))\nexcept TypeError as exc:print(str(exc))\n'),
    ('i64', '', "try:print('a:b'.partition(sep=':'))\nexcept TypeError as exc:print(str(exc))\n"),
    ('bigint', '', "try:print('a:b'.rpartition())\nexcept TypeError as exc:print(str(exc))\n"),
    ('i64', '', "try:print('a\\nb'.splitlines(count=1))\nexcept TypeError as exc:print(str(exc))\n"),
    ('bigint', '', "from collections import Counter\nc=Counter('ab')\ntry:\n    c.update([1],[2])\nexcept TypeError as e:\n    print(e)\ntry:\n    print(b'a:b'.partition())\nexcept TypeError as e:\n    print(e)\nprint(c)\n"),
)


class CaughtBindingErrors(unittest.TestCase):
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
