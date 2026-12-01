"""`for row in rows` reads unique rows in place when the row name is only viewed."""
import re
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


MATRIX = '''n, m = 3, 4
c = [[0] * m for _ in range(n)]
for i in range(n):
    for j in range(m):
        c[i][j] = (i + 1) * (j - 1)
c[1][2] += 5
for row in c:
    print(" ".join(map(str, row)), sum(row), len(row), row[0], row[-1], max(row), min(row))
    print(*row)
    print(1, *row, sep=",")
    if row:
        for x in row:
            print(x, end=";")
    print()
total = 0
for r in c:
    if r[0] < 0:
        continue
    total += r[0] + r[-1]
    if total > 6:
        break
print(total)
empty = [[0] * 2 for _ in range(0)]
for row in empty:
    print("never", row[0])
print(len(empty))
'''

ADJACENCY = '''g = [[] for _ in range(4)]
for a, b, w in ((0, 1, 5), (1, 2, 7), (0, 3, 2), (3, 2, 1)):
    g[a].append((b, w))
    g[b].append((a, w))
best = 0
for adj in g:
    for to, w in adj:
        best = max(best, to * w)
    print(len(adj), not adj)
print(best)
'''

FUNCTION = '''def solve(n):
    table = [[i * j for j in range(n)] for i in range(n)]
    table[0][0] = 9
    out = []
    for row in table:
        out.append(sum(row) + row[0])
    return out
print(solve(4), solve(0))
'''


class UniqueRowViewSelection(unittest.TestCase):
    def lowered(self, source):
        result = transpile(source, TranspileOptions(license='none'))
        self.assertTrue(result.success, result.diagnostics)
        return result.rust_source

    def viewed(self, source):
        return re.search(r'let native_temp_\d+:&Vec<', self.lowered(source)) is not None

    def test_read_only_row_loops_keep_unique_storage(self):
        for source in (MATRIX, ADJACENCY, FUNCTION):
            with self.subTest(source=source.splitlines()[0]):
                self.assertNotIn('native_shared_list(', self.lowered(source))
                self.assertTrue(self.viewed(source))

    def test_rows_that_outlive_or_escape_the_loop_stay_shared(self):
        prefix = 'c=[[1,2] for _ in range(2)]\n'
        for body in (
                'for row in c:\n    pass\nc[1][0]=7\nprint(row)\n',
                'keep=[]\nfor row in c:\n    keep.append(row)\nc[0][0]=5\nprint(keep)\n',
                'for row in c:\n    c[1][1]=9\n    print(row[1])\n',
                'for row in c:\n    row.append(3)\nprint(c)\n',
                'def f(r):\n    r[0]=4\n    return 0\nfor row in c:\n    print(f(row))\nprint(c)\n',
                'def f(x):\n    return str(x)\nfor row in c:\n    print(" ".join(map(f,row)))\n',
                'for row in c:\n    print(row)\nelse:\n    print(row is c[1])\n',
                'it=None\nfor row in c:\n    it=map(str,row)\nc[1][0]=8\nprint(list(it))\n'):
            with self.subTest(body=body):
                self.assertFalse(self.viewed(prefix + body))


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class UniqueRowViewExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_row_views_match_cpython(self):
        for source in (MATRIX, ADJACENCY, FUNCTION):
            with self.subTest(source=source.splitlines()[0]):
                self.compare(source)

    def test_shared_fallbacks_match_cpython(self):
        prefix = 'c=[[1,2] for _ in range(2)]\n'
        for body in (
                'for row in c:\n    pass\nc[1][0]=7\nprint(row)\n',
                'keep=[]\nfor row in c:\n    keep.append(row)\nc[0][0]=5\nprint(keep)\n',
                'for row in c:\n    c[1][1]=9\n    print(row[1])\n'):
            with self.subTest(body=body):
                self.compare(prefix + body)


if __name__ == '__main__':
    unittest.main()
