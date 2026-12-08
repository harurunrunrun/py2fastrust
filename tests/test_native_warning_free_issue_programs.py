"""Issue programs build without rustc warnings and print CPython's output."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

# (source, stdin, expected stdout or None to ask CPython; atcoder imports are not installed for CPython)
CASES = [('from atcoder.lazysegtree import LazySegTree\ndef join(a, b):\n    return a[0] + b[0], a[1] + b[1]\ndef update(delta, item):\n    return item[0] + item[1] * delta, item[1]\ndef turns(a, b):\n    return a + b\ndef solve():\n    tree = LazySegTree(join, (0,0), update, turns, 0, [(1,1)])\n    return tree.prod(0, int(input()))\nprint(solve())\n', '1\n', '(1, 1)\n'), ('from atcoder.modint import ModContext, raw\nwith ModContext(17):\n    print(raw(1).val())\n', '', '1\n'), ('path = tuple(map(int, input().split()))\ndef first():\n    return path[0]\ndef forward():\n    return first()\nprint(forward())\n', '1 2\n', None), ('elements = set(map(int, input().split()))\nprint((1, elements))\n', '1 2\n', None), ('values = {1, 2}\nprint({0: values})\n', '1 2\n', None), ('values = [1.0, 1e-17, -1.0]\nprint(sum(value for value in values))\n', '', None), ('values = sorted([(0, 1.0), (1, 2), (2, 3.0)])\nprint(sum(value for _, value in values))\n', '', None), ('items = [1]\nmatch items:\n    case [*rest]:\n        print(rest)\n', '', None), ('print(input().startswith(("N", "S")))\nprint(input().encode().endswith((b"N", b"S")))\n', 'N\nS\n', None), ('path = [1]\n\ndef reject():\n    path.append(2)\n    return False\n\nmatch path:\n    case [cell] if reject():\n        print(cell)\nprint(path)\n', '', None), ('n = int(input())\nwords = ("ab", "cd") if n else ("x",)\nprint("abc".startswith(words), "xcd".endswith(("cd", "zz")), "q".startswith(()))\nprint(b"abc".startswith((b"a",)), "abc".startswith(tuple(["z", "a"])))\n', '1\n', None), ('class Plan:\n    score = 3\n\ndel Plan.score\nPlan.score = 6\nprint(Plan.score)\n', '', None), ('n=int(input())\nprint(min((n,2),(0,1)))\nprint(max((n,2),(0,1)))\n', '-2\n', None), ('marks=[]\nclass Mark:\n    def __init__(self):marks.append(4)\ndef make():return Mark()\nmake()\nprint(marks)\n', '', None), ('class Mark: pass\ndef key(x):\n    return Mark()\na=[3]\na.sort(key=key)\nprint(a)\n', '', None), ('from collections import Counter\nledger = Counter({1:2})\nledger.subtract()\nledger.subtract(None)\nledger.update()\nprint(ledger)\n', '', None), ('keys=(lambda:width for width in [2])\nprint(next(keys)())\n', '', None), ('def make():\n    def size():\n        return 2\n    return size\nkeys=(make() for width in [2])\nprint(next(keys)())\n', '', None)]


class WarningFreeIssuePrograms(unittest.TestCase):
    def test_cases(self):
        for index, (source, stdin, expected) in enumerate(CASES):
            with self.subTest(index=index):
                if expected is None:
                    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60).stdout
                result = transpile(source, TranspileOptions(license='none', integer='i64', compact=False))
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
