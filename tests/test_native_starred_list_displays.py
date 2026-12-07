"""Starred list and tuple items in list displays expand in order like CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from collections import defaultdict


def trace(label, value):
    print("eval", label)
    return value


def solve():
    days = defaultdict(list)
    days[0].append(2)
    days[0].append(4)
    print([0, *days[0], 6])
    print([*days[3]], len(days))
    plain = {1: [7, 8]}
    pair = (5, 6)
    n = int(input())
    run = tuple(range(n))
    print([*plain[1], 9, *pair, *run])
    print([trace("a", 1), *trace("b", [2, 3]), trace("c", 4)])
    nested = [[1], [2, 3]]
    print([*nested[1], *nested[0]])


solve()
'''


class StarredListDisplays(unittest.TestCase):
    def test_i64(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input='3\n', capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input='3\n', capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
