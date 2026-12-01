"""Functions that only index and item-store a list parameter borrow the
caller's list mutably instead of forcing shared list storage."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


SORT = '''def swap_sort(values, k):
    n = len(values)
    for i in range(n):
        for j in range(n - 1 - i):
            if values[j] > values[j + 1]:
                values[j], values[j + 1] = values[j + 1], values[j]
    values[0] += k
def outer(a):
    swap_sort(a, 1)
    return a[0] + a[-1]
data = [5, 3, 9, 1]
print(outer(data), data)
other = [2, 1]
swap_sort(other, 10)
print(other)
def scale(values, flag):
    if flag:
        for i in range(len(values)):
            values[i] = values[i] * 2
scale(other, True)
scale(other, False)
print(other)
'''

ROWS = '''def transform(values, inverse, modulus):
    n = len(values)
    for i in range(n):
        values[i] = (values[i] * 3 + 1) % modulus
    if inverse:
        values[0], values[n - 1] = values[n - 1], values[0]
rows = [[i * 4 + j for j in range(4)] for i in range(3)]
for row in rows:
    transform(row, False, 97)
for row in rows:
    transform(row, True, 101)
for row in rows:
    print(*row)
print(rows[0][0] + rows[2][3])
'''

# Each program keeps shared storage for the list, and still matches CPython.
SHARED = (
    # The caller iterates the list it lends.
    'def bump(v, i):\n    v[i] += 1\nc = [4, 5]\nfor x in c:\n    bump(c, 1)\nprint(c)\n',
    # An intermediate function iterates its parameter before passing it on.
    'def bump(v, i):\n    v[i] += 1\ndef walk(v):\n    t = sum(x for x in v)\n    bump(v, 0)\n    return t\n'
    'a = [1, 2]\nprint(walk(a), a)\n',
    # The function is referenced other than by a direct call.
    'def bump(v, i):\n    v[i] += 1\nalias = bump\nb = [0, 0]\nalias(b, 1)\nbump(b, 0)\nprint(b)\n',
    # The same list is passed twice.
    'def move(a, b):\n    a[0] = b[1]\nd = [1, 2]\nmove(d, d)\nprint(d)\n',
    # The function also reads the list through a module name.
    'g = [1, 2]\ndef put(v):\n    v[0] = g[1] + 5\nput(g)\nprint(g)\n',
    # The function appends to its parameter.
    'def grow(v):\n    v[0] = 3\n    v.append(1)\ne = [0]\ngrow(e)\nprint(e)\n',
)

# A read-only list parameter that is dead on one branch of a join.
READ_ONLY_JOIN = ('def show(values, flag):\n    if flag:\n        for i in range(len(values)):\n'
                  '            print(values[i])\na = [1, 2]\nshow(a, True)\nshow(a, False)\nprint(a)\n')


class MutableListArgumentSelection(unittest.TestCase):
    def lowered(self, source):
        result = transpile(source, TranspileOptions(license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        return result.rust_source

    def test_item_only_parameters_borrow_mutably(self):
        for source in (SORT, ROWS):
            with self.subTest(source=source.splitlines()[0]):
                lowered = self.lowered(source)
                self.assertIn(': &mut [', lowered)
                self.assertNotIn('native_shared_list(', lowered)
                self.assertNotIn('ClassScope', lowered)

    def test_unproved_lends_keep_shared_lists(self):
        for source in SHARED:
            with self.subTest(source=source):
                self.assertNotIn(': &mut [', self.lowered(source))


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class MutableListArgumentExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in (SORT, ROWS, READ_ONLY_JOIN, *SHARED):
            with self.subTest(source=source):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
