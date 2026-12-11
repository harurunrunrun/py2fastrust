"""Class frames: nested list reads, lengths and stores through borrowed rows."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


NESTED = '''
class Box:
    def __init__(self, rows):
        self.rows = rows

    def total(self, i):
        rows = self.rows
        s = 0
        for j in range(len(rows[i])):
            s += rows[i][j] * (j + 1)
        return s


def deep(t, i, j, k):
    return t[i][j][k] + t[i][j][-1] + len(t[i][j]) + len(t[i])


def run():
    a = [[i * 3 + j for j in range(3)] for i in range(4)]
    b = [[2, 1], [0, 3]]
    print(a[2][1], a[-1][-1], a[b[0][1]][b[1][1] - 1], len(a[3]))
    box = Box(a)
    print(box.total(0), box.total(3))
    t = [[[i + j + k for k in range(3)] for j in range(2)] for i in range(2)]
    print(deep(t, 1, 0, 2), deep(t, 0, 1, 0))
    for i in range(4):
        for j in range(3):
            a[i][j] = a[i][j] * 2 + b[i % 2][j % 2]
    print(a)
    a[1][-1] = -7
    a[0][a[0][0]] = 9
    print(a[0], a[1])
    r = [0, 0]
    c = [r, r]
    c[0][1] = 5
    print(c[1][1], c)
    try:
        print(a[9][0])
    except IndexError as error:
        print('read', error)
    try:
        print(a[0][9])
    except IndexError as error:
        print('read', error)
    try:
        a[0][9] = 1
    except IndexError as error:
        print('store', error)
    try:
        a[9][0] = 1
    except IndexError as error:
        print('store', error)
    try:
        print(len(a[9]))
    except IndexError as error:
        print('len', error)


def order():
    a = [[1]]
    try:
        print(a[5][j])
    except IndexError as error:
        print('first', error)
    except UnboundLocalError:
        print('wrong')
    try:
        print(a[0][j])
    except UnboundLocalError as error:
        print('second', error)
    j = 0
    print(a[0][j])


def unions():
    rows = [[0] * 3 for _ in range(2)]
    rows[0][1] = [7, 8]
    rows[1][2] = [4]
    print(rows[0][1][1], len(rows[0][1]), rows[1][2][0], len(rows[1][2]))
    try:
        print(rows[0][0][0])
    except TypeError as error:
        print('item', error)
    try:
        print(len(rows[1][0]))
    except TypeError as error:
        print('len', error)
    try:
        print(rows[0][0][k])
    except UnboundLocalError as error:
        print('index first', error)
    except TypeError:
        print('wrong')
    k = 0
    print(rows[0][1][k])


run()
order()
unions()
'''

OWNED = '''
class Fenwick:
    def __init__(self, n):
        self.n = n
        self.data = [0 for _ in range(n)]

    def add(self, p, x):
        p += 1
        while p <= self.n:
            self.data[p - 1] += x
            p += p & -p

    def sum0(self, r):
        s = 0
        while r > 0:
            s += self.data[r - 1]
            r -= r & -r
        return s


trees = []
for size in (3, 5):
    trees.append(Fenwick(size))
trees[0].add(1, 5)
trees[1].add(4, 2)
trees[1].add(0, 1)
shared = Fenwick(2)
group = []
group.append(shared)
group.append(shared)
group[0].add(0, 3)
group[1].add(1, 4)
print(trees[0].sum0(3), trees[1].sum0(5), trees[1].sum0(1), shared.sum0(2), group[1].sum0(1))
'''


class BorrowedListRows(unittest.TestCase):
    def check(self, source, integer):
        expected = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=60)
        result = transpile(source, TranspileOptions(license='none', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)
        self.assertEqual(actual.returncode, expected.returncode, actual.stderr)
        return result.rust_source

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_nested_rows_match_cpython(self):
        for integer in ('i64', 'bigint'):
            with self.subTest(integer=integer):
                rust = self.check(NESTED, integer)
                # The nested reads borrow their rows instead of cloning them.
                self.assertIn('(row)=>unsafe{row.try_borrow_unguarded()}', rust)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_appended_owner_keeps_embedded_field_and_identity(self):
        for integer in ('i64', 'bigint'):
            with self.subTest(integer=integer):
                rust = self.check(OWNED, integer)
                self.assertRegex(rust, r'field_[0-9]+:Option<Vec<NativeInt>>')


if __name__ == '__main__':
    unittest.main()
