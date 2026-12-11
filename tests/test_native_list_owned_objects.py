"""Instances that live only in list slots are stored inline and lent to their methods."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


LISTED = '''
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

    def check(self, r):
        if r > self.n:
            raise ValueError('too far: ' + str(r))
        return self.total(r)


trees = []
log = []


def grow():
    trees.append(Tree(2))
    return 1


def build(sizes):
    for size in sizes:
        trees.append(Tree(size))


build([3, 5])
trees[0].add(1, 5)
trees[-1].add(4, 2)
alias = trees
alias[1].add(0, grow())
print(len(trees), trees[0].total(3), trees[1].total(5), trees[2].total(2))
trees[grow()].add(1, 7)
print(len(trees), trees[1].total(5), trees[-1].total(2))
try:
    trees[9].add(0, 1)
except IndexError as error:
    print('index', error)
print(trees[0].check(9))
'''

ALIASED = '''
class Tree:
    def __init__(self, n):
        self.data = [0] * n

    def add(self, p, x):
        self.data[p] += x


trees = []
trees.append(Tree(3))
first = trees[0]
first.add(1, 4)
trees[0].add(1, 1)
print(trees[0].data, first.data, first is trees[0])
'''


class ListOwnedObjects(unittest.TestCase):
    def check(self, source):
        directory = Path(tempfile.mkdtemp())
        try:
            main = directory / 'main.py'
            main.write_text(source)
            expected = subprocess.run([sys.executable, str(main)], capture_output=True, text=True, timeout=60)
            frames = lambda text: re.findall(r'File "[^"]+", line (\d+), in ([^\n]+)', text)
            sources = {}
            for integer in ('i64', 'bigint'):
                result = transpile(source, TranspileOptions(license='none', integer=integer, filename=str(main), compact=False))
                self.assertTrue(result.success, result.diagnostics)
                sources[integer] = result.rust_source
                rust = directory / f'{integer}.rs'
                rust.write_text(result.rust_source)
                binary = directory / integer
                built = subprocess.run(['rustc', '--edition=2021', '-O', str(rust), '-o', str(binary)],
                                       capture_output=True, text=True, timeout=600)
                self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
                binary.unlink()
                self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)
                if expected.stderr:
                    self.assertEqual(actual.stderr.strip().splitlines()[-1], expected.stderr.strip().splitlines()[-1])
                    self.assertEqual(frames(actual.stderr), frames(expected.stderr))
            return sources
        finally:
            shutil.rmtree(directory)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_list_slots_hold_instances_inline(self):
        sources = self.check(LISTED)
        for rust in sources.values():
            self.assertIn('type ClassHandle_0=ClassData_0;', rust)
            self.assertIn('.as_ptr()})[', rust)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_element_alias_keeps_reference_layout(self):
        sources = self.check(ALIASED)
        for rust in sources.values():
            self.assertNotIn('.as_ptr()})[', rust)


if __name__ == '__main__':
    unittest.main()
