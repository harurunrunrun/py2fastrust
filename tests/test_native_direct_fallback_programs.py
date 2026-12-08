"""Programs the direct lowering rejects are converted on the class-frame path and match CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3\n4\n5\n', 'a=[1]\nfor i in range(int(input())):\n print(a)\n if i==2:\n  a="end"\n  break\nprint(a)\n'),
    ('i128', '3\n4\n5\n', 'a=[1]\nfor i in range(int(input())):\n print(a)\n if i==2:\n  a="end"\n  break\nprint(a)\n'),
    ('bigint', '3\n4\n5\n', 'a=[1]\nfor i in range(int(input())):\n print(a)\n if i==2:\n  a="end"\n  break\nprint(a)\n'),
    ('i64', '3\n4\n5\n', 'flag=int(input())\nitems={1:2}\nchosen=items if flag else {}\nprint(chosen)\n'),
    ('i64', '3\n4\n5\n', 'from bisect import bisect_left\nclass S:\n def run(self):return bisect_left((1,3),2)\nprint(S().run())\n'),
    ('i128', '3\n4\n5\n', 'from bisect import bisect_left\nclass S:\n def run(self):return bisect_left((1,3),2)\nprint(S().run())\n'),
    ('bigint', '3\n4\n5\n', 'from bisect import bisect_left\nclass S:\n def run(self):return bisect_left((1,3),2)\nprint(S().run())\n'),
    ('i64', '3\n4\n5\n', 'values=[3,1,2]\nvalues.sort(key=lambda item:len(values))\n'),
    ('i64', '3\n4\n5\n', 'print(len())\n'),
    ('i64', '3\n4\n5\n', 'print(len([1],[2]))\n'),
    ('i64', '3\n4\n5\n', 'print(len(obj=[1]))\n'),
    ('i64', '3\n4\n5\n', 'nan=float("nan")\na=[nan]\nprint(a.remove(nan),a)\n'),
    ('i128', '3\n4\n5\n', 'nan=float("nan")\na=[nan]\nprint(a.remove(nan),a)\n'),
    ('bigint', '3\n4\n5\n', 'nan=float("nan")\na=[nan]\nprint(a.remove(nan),a)\n'),
    ('i64', '3\n4\n5\n', 'print(1.0 in [1,2])\n'),
    ('i64', '3\n4\n5\n', 'x=[1]\nrows=[None]*2\nrows[0]=x\nx.append(2)\nprint(rows)\n'),
    ('i64', '3\n4\n5\n', 'a=[1]\nprint(a.index(value=1))\n'),
    ('i64', '3\n4\n5\n', 'values={0:1}\nvalues[0],other=2,3\nprint(values,other)\n'),
    ('i64', '3\n4\n5\n', 'import sys\nsys.setrecursionlimit(5)\nprint(1)\n'),
    ('i64', '3\n4\n5\n', 'import sys\nn=10**6\nsys.setrecursionlimit(n)\nprint(1)\n'),
    ('i64', '3\n4\n5\n', 'import sys\ndef main():\n print(int(input()))\n input=sys.stdin.readline\nmain()\n'),
    ('i128', '3\n4\n5\n', 'import sys\ndef main():\n print(int(input()))\n input=sys.stdin.readline\nmain()\n'),
    ('bigint', '3\n4\n5\n', 'import sys\ndef main():\n print(int(input()))\n input=sys.stdin.readline\nmain()\n'),
    ('i64', '3\n4\n5\n', "print(input(prompt='x'))"),
    ('i64', '3\n4\n5\n', 'values=[1]\nvalues.sort(unknown=True)'),
    ('i64', '3\n4\n5\n', 'D={(1,2):7}\nfor key in D:\n D[key]=8\n'),
    ('i128', '3\n4\n5\n', 'D={(1,2):7}\nfor key in D:\n D[key]=8\n'),
    ('bigint', '3\n4\n5\n', 'D={(1,2):7}\nfor key in D:\n D[key]=8\n'),
    ('i64', '3\n4\n5\n', "rows=[tuple([1,'a']),tuple([2,'b'])]\nrows.sort()\n"),
    ('i128', '3\n4\n5\n', "rows=[tuple([1,'a']),tuple([2,'b'])]\nrows.sort()\n"),
    ('bigint', '3\n4\n5\n', "rows=[tuple([1,'a']),tuple([2,'b'])]\nrows.sort()\n"),
    ('i64', '3\n4\n5\n', "x=float('nan')\nvalues=[x]\nalias=values\nprint(alias.count(x))\n"),
    ('i128', '3\n4\n5\n', "x=float('nan')\nvalues=[x]\nalias=values\nprint(alias.count(x))\n"),
    ('bigint', '3\n4\n5\n', "x=float('nan')\nvalues=[x]\nalias=values\nprint(alias.count(x))\n"),
    ('i64', '3\n4\n5\n', 'for (x,) in [1]:pass\n'),
    ('i128', '3\n4\n5\n', 'for (x,) in [1]:pass\n'),
    ('bigint', '3\n4\n5\n', 'for (x,) in [1]:pass\n'),
    ('i64', '3\n4\n5\n', 'seen = [0]\nroute = [0]\n\ndef locate():\n    seen[0] += 1\n    return 0\n\nroute[locate()], extra = 8, 9\nprint(seen[0], route[0], extra)\n'),
    ('bigint', '3\n4\n5\n', 'seen = [0]\nroute = [0]\n\ndef locate():\n    seen[0] += 1\n    return 0\n\nroute[locate()], extra = 8, 9\nprint(seen[0], route[0], extra)\n'),
)


class DirectFallbackPrograms(unittest.TestCase):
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
                self.assertEqual(actual.returncode == 0, expected.returncode == 0)


if __name__ == '__main__':
    unittest.main()
