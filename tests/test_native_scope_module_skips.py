"""Cross-module calls into callees that never read module globals keep the caller context."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


LIB = '''
SCALE = 3
counter = [0]


class Tree:
    def __init__(self, n):
        self.n = n
        self.data = [0] * n

    def add(self, p, x):
        p += 1
        while p <= self.n:
            self.data[p - 1] += x
            p += p & -p

    def total(self, r):
        s = 0
        while r > 0:
            s += self.data[r - 1]
            r -= r & -r
        return s

    def scaled(self, r):
        return self.total(r) * SCALE

    def check(self, r):
        if r > self.n:
            raise ValueError('too far: ' + str(r))
        return self.total(r)


def depth(n):
    if n == 0:
        return 0
    return depth(n - 1) + 1


def bump():
    counter[0] += SCALE
    return counter[0]


def walk(n, f):
    for i in range(n):
        f(i)
'''

MAIN = '''
from lib import Tree, depth, bump, walk
import lib

SCALE = 100
trees = [Tree(4), Tree(6)]
acc = [0]


def visit(i):
    trees[i % 2].add(i % 4, i + 1)
    acc[0] += trees[i % 2].total(3)


walk(8, visit)
print(acc[0], trees[0].total(4), trees[1].scaled(6), depth(20), bump(), bump(), lib.counter[0], SCALE)
lib.SCALE = 5
print(trees[1].scaled(2), trees[0].check(4))
print(trees[0].check(9))
'''


class ScopeModuleSkips(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_globals_and_tracebacks_match_cpython(self):
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'lib.py').write_text(LIB)
            main = directory / 'main.py'
            main.write_text(MAIN)
            expected = subprocess.run([sys.executable, str(main)], capture_output=True, text=True, timeout=60)
            frames = lambda text: re.findall(r'File "[^"]+", line (\d+), in ([^\n]+)', text)
            for integer in ('i64', 'bigint'):
                with self.subTest(integer=integer):
                    result = transpile(MAIN, TranspileOptions(license='none', integer=integer, filename=str(main)))
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertIn('ClassScopeView::Borrowed(&', result.rust_source)
                    rust = directory / f'{integer}.rs'
                    rust.write_text(result.rust_source)
                    binary = directory / integer
                    built = subprocess.run(['rustc', '--edition=2021', '-O', str(rust), '-o', str(binary)],
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
                    binary.unlink()
                    self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)
                    self.assertEqual(actual.stderr.strip().splitlines()[-1], expected.stderr.strip().splitlines()[-1])
                    self.assertEqual(frames(actual.stderr), frames(expected.stderr))
        finally:
            shutil.rmtree(directory)


if __name__ == '__main__':
    unittest.main()
