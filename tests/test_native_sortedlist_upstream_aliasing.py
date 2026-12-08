"""Bundled SortedList matches upstream sortedcontainers 2.4.0 aliasing (outputs recorded from upstream)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

# (source, stdin, expected stdout or None to ask CPython; atcoder imports are not installed for CPython)
CASES = [('from sortedcontainers import SortedList\n\nqueue = SortedList([10, 20])\nprior = queue.islice(0, 2)\nqueue.update([5])\nprint(list(prior))\n', '', '[10, 20]\n'), ('from sortedcontainers import SortedList\n\nqueue = SortedList()\nprior = reversed(queue)\nqueue.add(5)\nprint(list(prior))\n', '', '[]\n'), ('from sortedcontainers import SortedList\n\nqueue = SortedList(range(1001))\nprior = iter(queue)\nprint(next(prior))\nqueue.clear()\nprint(len(list(prior)))\n', '', '0\n999\n'), ('from sortedcontainers import SortedList\n\nprint(SortedList([0, 1, 2]) == range(3))\n', '', 'True\n'), ("from sortedcontainers import SortedList\n\nqueue = SortedList([0, 1, 2])\ntry:\n    print(queue < range(4))\nexcept TypeError:\n    print('TypeError')\n", '', 'True\n'), ('from sortedcontainers import SortedSet\n\n\nunion = SortedSet([1, 2])\nunion_audit = union\nunion |= [3]\nprint(len(union), len(union_audit), union is union_audit)\n\nintersection = SortedSet([1, 2])\nintersection_audit = intersection\nintersection &= [2]\nprint(len(intersection), len(intersection_audit), intersection is intersection_audit)\n\ndifference = SortedSet([1, 2])\ndifference_audit = difference\ndifference -= [2]\nprint(len(difference), len(difference_audit), difference is difference_audit)\n\nsymmetric = SortedSet([1, 2])\nsymmetric_audit = symmetric\nsymmetric ^= [2]\nprint(len(symmetric), len(symmetric_audit), symmetric is symmetric_audit)\n', '', '3 3 True\n1 1 True\n1 1 True\n1 1 True\n'), ('from sortedcontainers import SortedSet\nn = int(input())\na = SortedSet(range(n))\nalias = a\na |= [n + 5, 1]\na -= [0]\na &= range(1, n + 10)\na ^= [2, 100]\nprint(len(alias), alias[0], alias[-1], 2 in alias, alias is a, a.bisect_left(3))\n', '5\n', '5 1 100 False True 1\n')]


class SortedListUpstreamAliasing(unittest.TestCase):
    def test_cases(self):
        for index, (source, stdin, expected) in enumerate(CASES):
            with self.subTest(index=index):
                if expected is None:
                    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60).stdout
                result = transpile(source, TranspileOptions(license='none', integer='i64', arithmetic='python'))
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
