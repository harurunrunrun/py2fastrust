"""str.join consumes generator expressions at once, so they need no retained frame,
and rows read only inside such finished comprehensions keep unique storage."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
from py2fastrust.frontend import build_program
from py2fastrust.native_frame_selection import select_frames
import test_native_mapping_mutations as execution


TABLE = '''n = 5
size = 1 << n
f = [[0] * size for _ in range(n + 1)]
for mask in range(size):
    f[mask.bit_count()][mask] = mask * 3 + 1
for r in range(n + 1):
    for mask in range(size):
        if mask & 1:
            f[r][mask] = (f[r][mask] + f[r][mask ^ 1]) % 97
print(" ".join(str(f[mask.bit_count()][mask]) for mask in range(size)))
print([f[k][k] for k in range(n)], sum(f[2][j] for j in range(size)))
print(max(f[i][j] for i in range(n) for j in range(size) if i != j))
sep = ", "
print(sep.join(str(f[1][j]) for j in range(4)), "".join(str(j) for j in range(0)))
'''

FUNCTION = '''def solve(n):
    f = [[i * j for j in range(n)] for i in range(n)]
    f[0][0] = 7
    out = "-".join(str(f[i][(i + 1) % n]) for i in range(n))
    best = min(f[i][j] for i in range(n) for j in range(n) if (i ^ j).bit_length() > 1)
    f[1][1] = 5
    print(out, best, [f[k][k] for k in range(n)])
    return best
print(solve(4), solve(3))
'''


def frames(source):
    return select_frames(build_program(source, 'probe.py').main, integer='i64').reasons


class EagerComprehensionRowSelection(unittest.TestCase):
    def lowered(self, source):
        result = transpile(source, TranspileOptions(license='none'))
        self.assertTrue(result.success, result.diagnostics)
        return result.rust_source

    def test_joined_generators_and_comprehension_reads_stay_scalar_and_unique(self):
        for source in (TABLE, FUNCTION):
            with self.subTest(source=source.splitlines()[0]):
                self.assertEqual(frames(source), ())
                self.assertNotIn('native_shared_list(', self.lowered(source))

    def test_unproved_consumers_keep_their_paths(self):
        retained = (
            'g=(str(i) for i in range(3))\nprint(" ".join(g))\n',
            'print("|".join(str(v) for v in []))\n',
            'x=[1]\nsep=" " if x else b" "\nprint(sep.join(str(i).encode() for i in range(3)))\n')
        for source in retained:
            with self.subTest(source=source):
                self.assertIn('retained original generator-expression frame', frames(source))
        prefix = 'f=[[1,2] for _ in range(2)]\n'
        shared = (
            'g=(f[0][j] for j in range(2))\nf[0][0]=9\nprint(list(g))\n',
            'def h():\n    return f[1][0]\nprint(h())\n')
        for body in shared:
            with self.subTest(body=body):
                result = transpile(prefix + body, TranspileOptions(license='none'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertTrue('native_shared_list(' in result.rust_source or 'ClassScope' in result.rust_source)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class EagerComprehensionRowExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in (TABLE, FUNCTION):
            with self.subTest(source=source.splitlines()[0]):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
