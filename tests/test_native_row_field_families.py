"""Instance list-of-list fields whose rows are private keep inline rows."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


FAMILY = '''
class Table:
    def __init__(self, n, h):
        self.n = n
        self.grid = grid = [[-1] * h for _ in range(n)]
        self.pairs = pairs = [[] for _ in range(n)]
        self.marks = marks = [[] for _ in range(n)]
        self.deep = [[[] for _ in range(2)] for _ in range(n)]
        for i in range(n):
            for j in range(h):
                grid[i][j] = i * h + j
            pairs[i].append((i, -i))
            pairs[i].append((i + 1, i * 2))
        self._fill()
        for i in range(n):
            marks[i] = [0] * len(pairs[i])
            for j, (a, b) in enumerate(pairs[i]):
                marks[i][j] = a + b
        for i in range(n):
            if i % 2:
                marks[i][0] = [-1] * (i + 2)

    def _fill(self):
        grid, deep = self.grid, self.deep
        for i in range(self.n):
            deep[i][i % 2].append((grid[i][0], i))
            deep[i] = [[(i, i)], deep[i][1]]

    def query(self, i, k):
        grid, pairs, marks, deep, n = self.grid, self.pairs, self.marks, self.deep, self.n
        total = grid[i][k] + len(grid[i]) + len(pairs[i]) + pairs[i][-1][0]
        a, b = pairs[i][0]
        row = marks[i][0]
        extra = marks[i][0][k] if i % 2 and k < len(marks[i][0]) else -5
        if i % 2:
            marks[i][0][0] += 1
            marks[i][0][1] = 9
        return total, a, b, extra, len(deep[i]), deep[i][0][0][1], n

    def broken(self, i):
        marks = self.marks
        try:
            return marks[i][0][0]
        except TypeError as error:
            return str(error)

    def lengths(self, i):
        marks = self.marks
        try:
            return len(marks[i][0])
        except TypeError as error:
            return str(error)


t = Table(5, 3)
for i in range(5):
    print(t.query(i, 1), t.broken(i), t.lengths(i))
grid = t.grid
print(len(grid))
try:
    t.query(9, 0)
except IndexError as error:
    print('index', error)
try:
    t.query(1, 7)
except IndexError as error:
    print('item', error)
'''

ESCAPING = '''
class Table:
    def __init__(self, n):
        self.rows = rows = [[0] * 2 for _ in range(n)]
        first = rows[0]
        first[1] = 5

    def get(self, i, j):
        rows = self.rows
        return rows[i][j]


t = Table(3)
print(t.get(0, 1), t.rows)
'''

INLINE_LEAVES = '''
class Index:
    def __init__(self, sizes):
        n = len(sizes)
        self.first = first = [[] for _ in range(n)]
        for i in range(n):
            first[i] = [0] * sizes[i]
            for j in range(sizes[i]):
                if (i + j) % 2 == 0:
                    first[i][j] = [-1] * (j + 2)
                    for k in range(j + 2):
                        first[i][j][k] = i * 10 + k
        first[0].append(7)

    def get(self, i, j, k):
        first = self.first
        try:
            return first[i][j][k]
        except (TypeError, IndexError) as error:
            return str(error)

    def put(self, i, j, k, v):
        first = self.first
        try:
            first[i][j][k] = v
            return first[i][j][k]
        except (TypeError, IndexError) as error:
            return str(error)

    def width(self, i):
        first = self.first
        return len(first[i])

    def size(self, i, j):
        first = self.first
        try:
            return len(first[i][j])
        except TypeError as error:
            return str(error)


x = Index([3, 4, 1])
for i in range(3):
    for j in range(4):
        print(x.get(i, j, 1), x.size(i, j) if j < x.width(i) else '-')
print(x.put(0, 0, 1, 99), x.put(0, 1, 0, 5), x.put(1, 1, 9, 5), x.get(0, 3, 0), x.get(1, 1, -1))
'''

LIVE_LOOPS = '''
class Rows:
    def __init__(self, n):
        self.t = t = [[0] * 3 for _ in range(n)]
        out = []
        for x in t[0]:
            t[0][2] = 7
            out.append(x)
        for j, x in enumerate(t[1], 5):
            t[1][2] = j
            out.append((j, x))
        print(out)


Rows(2)
items = [1, 2, 3]
seen = []
for j, x in enumerate(items):
    if j < 2:
        items.append(x * 10)
    seen.append((j, x))
for j, (a, b) in enumerate([(1, 2), (3, 4)], -1):
    seen.append(j * a + b)
print(seen)
'''


class RowFieldFamilies(unittest.TestCase):
    def check(self, source):
        directory = Path(tempfile.mkdtemp())
        try:
            main = directory / 'main.py'
            main.write_text(source)
            expected = subprocess.run([sys.executable, str(main)], capture_output=True, text=True, timeout=60)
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
            return sources
        finally:
            shutil.rmtree(directory)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_private_rows_are_inline(self):
        for rust in self.check(FAMILY).values():
            self.assertRegex(rust, r'Option<Rc<RefCell<Vec<Vec<')

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_aliased_row_keeps_reference_rows(self):
        for rust in self.check(ESCAPING).values():
            self.assertNotRegex(rust, r'Option<Rc<RefCell<Vec<Vec<')

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_union_leaves_are_inline(self):
        for rust in self.check(INLINE_LEAVES).values():
            self.assertIn('ClassRowLeaf2<', rust)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_iterated_rows_see_item_stores(self):
        for rust in self.check(LIVE_LOOPS).values():
            self.assertNotIn('enumerate_pull', rust)



if __name__ == '__main__':
    unittest.main()
