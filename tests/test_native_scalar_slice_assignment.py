"""Slice assignment into typed lists of immutable items, and the list typing
around it, stay on the scalar path and match CPython."""
import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from py2fastrust.api import build_program
from py2fastrust.native_frame_selection import select_frames
import test_native_mapping_mutations as execution


STORES = '''def grow(values, k):
    values[k:k] = [k, k]
    values[-1:] = []
    return len(values)
def shift(values):
    values[1:] = values
    values[::-1] = values
    return values
def calls(tag):
    print('bound', tag)
    return 2
a = [1, 2, 3, 4, 5, 6]
print(grow(a, 1), a)
print(shift([1, 2, 3]))
a[calls(1):calls(2) + 1] = [7]
a[100:] = [8]
a[-100:1] = [9, 9]
a[5:2] = [0]
a[::-2] = [x * 10 for x in a[::2]]
a[1:5:1] = [4]
print(a)
b = [True, False]
b[0:1] = [False, True, True]
print(b)
'''

PACK = '''def pack(rows, stride, width):
    flat = [0] * (len(rows) * stride)
    position = 0
    for row in rows:
        if len(row) > width:
            row = row[:width]
        flat[position:position + len(row)] = row
        position += stride
    return flat
rows = [[1, 2, 3], [4], [5, 6, 7, 8]]
values = pack(rows, 3, 3)
print(values, ' '.join(map(str, values)))
kept = []
for row in rows:
    extended = row + [0] * (3 - len(row))
    extended[0] += 10
    kept.append(extended)
print(kept, rows)
'''

EMPTY = '''def product(a, b):
    if not a or not b:
        return []
    c = [0] * (len(a) + len(b) - 1)
    for i in range(len(a)):
        for j in range(len(b)):
            c[i + j] += a[i] * b[j]
    return c
print(product([1, 2], [3, 4, 5]), product([], [1]))
c = product([2], [3])
c.append(7)
print(c)
'''

ERRORS = (STORES + 'a[::2] = [1]\n', STORES + 'a[::0] = []\n')


class ScalarSliceAssignmentSelection(unittest.TestCase):
    def test_programs_use_the_scalar_path(self):
        for source in (STORES, PACK, EMPTY):
            frames = select_frames(build_program(source, 'x.py', (), ()).main, integer='i64')
            self.assertFalse(frames.required, frames.reasons)
            for integer in ('i64', 'i128', 'bigint'):
                with self.subTest(source=source.splitlines()[0], integer=integer):
                    result = transpile(source, TranspileOptions(integer=integer, license='none', arithmetic='python'))
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertNotIn('ClassScope', result.rust_source)

    def test_framed_slice_stores_are_still_selected(self):
        source = 'rows = [[1], [2]]\nrows[0:1] = [[3]]\nprint(rows)\n'
        frames = select_frames(build_program(source, 'x.py', (), ()).main, integer='i64')
        self.assertTrue(frames.required)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ScalarSliceAssignmentExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in (STORES, PACK, EMPTY, *ERRORS):
            with self.subTest(source=source.splitlines()[-1]):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
