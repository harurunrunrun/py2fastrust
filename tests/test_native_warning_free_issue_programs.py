"""Issue programs build without rustc warnings and print CPython's output."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

# (source, stdin, expected stdout or None to ask CPython; atcoder imports are not installed for CPython)
CASES = [('from atcoder.lazysegtree import LazySegTree\ndef join(a, b):\n    return a[0] + b[0], a[1] + b[1]\ndef update(delta, item):\n    return item[0] + item[1] * delta, item[1]\ndef turns(a, b):\n    return a + b\ndef solve():\n    tree = LazySegTree(join, (0,0), update, turns, 0, [(1,1)])\n    return tree.prod(0, int(input()))\nprint(solve())\n', '1\n', '(1, 1)\n'), ('from atcoder.modint import ModContext, raw\nwith ModContext(17):\n    print(raw(1).val())\n', '', '1\n'), ('path = tuple(map(int, input().split()))\ndef first():\n    return path[0]\ndef forward():\n    return first()\nprint(forward())\n', '1 2\n', None), ('elements = set(map(int, input().split()))\nprint((1, elements))\n', '1 2\n', None), ('values = {1, 2}\nprint({0: values})\n', '1 2\n', None), ('values = [1.0, 1e-17, -1.0]\nprint(sum(value for value in values))\n', '', None), ('values = sorted([(0, 1.0), (1, 2), (2, 3.0)])\nprint(sum(value for _, value in values))\n', '', None)]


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
