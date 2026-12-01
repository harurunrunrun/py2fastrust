"""`for row in rows: row[i] = value` updates unique rows in place through a
mutable view when the loop body never reads the owner of the rows."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


TABLE = '''n = 3
size = 8
ranked = [[0] * size for _ in range(n + 1)]
for mask in range(size):
    ranked[mask.bit_count()][mask] = mask + 1
for bit in range(n):
    step = 1 << bit
    for mask in range(size):
        if mask & step:
            for row in ranked:
                row[mask] = (row[mask] + row[mask ^ step]) % 97
for row in ranked:
    row[0] += row[1] * 3
    if row[0] > 8:
        continue
    row[-1] = (row[0] + row[2]) % 10
    if row[-1] == 4:
        break
for row in ranked:
    print(*row)
def run(k):
    t = [[i + j for j in range(4)] for i in range(3)]
    for line in t:
        for j in range(len(line)):
            line[j] = line[j] * k % 1000
    print(t[0][0] + t[0][3], t[2][3])
run(7)
run(0)
'''

# Each body reads the owner or lets a row escape, so rows stay shared.
SHARED = (
    'for row in c:\n    row[0] = c[1][0] + 1\nprint(c)\n',
    'for r in c:\n    for s in c:\n        r[0] += s[1]\nprint(c)\n',
    'keep = None\nfor row in c:\n    row[1] = 5\n    keep = row\nkeep[0] = 9\nprint(c)\n',
    'for row in c:\n    row[0] = len(c)\nprint(c)\n',
)


class MutableRowViewSelection(unittest.TestCase):
    def lowered(self, source):
        result = transpile(source, TranspileOptions(license='none'))
        self.assertTrue(result.success, result.diagnostics)
        return result.rust_source

    def test_item_stores_use_mutable_unique_rows(self):
        source = self.lowered(TABLE)
        self.assertNotIn('native_shared_list(', source)
        self.assertIn('.iter_mut();', source)

    def test_owner_reads_and_escapes_keep_shared_rows(self):
        for body in SHARED:
            with self.subTest(body=body):
                self.assertNotIn('.iter_mut();', self.lowered('c = [[1, 2] for _ in range(3)]\n' + body))


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class MutableRowViewExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        self.compare(TABLE)
        for body in SHARED:
            with self.subTest(body=body):
                self.compare('c = [[1, 2] for _ in range(3)]\n' + body)


if __name__ == '__main__':
    unittest.main()
