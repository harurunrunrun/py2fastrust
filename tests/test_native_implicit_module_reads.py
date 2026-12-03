"""Functions that read main-module data receive it as call arguments on the
scalar path; programs the scalar path cannot lower keep namespace frames."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


TREE = '''n = int(input())
parent = [max(0, (i - 1) // 2) for i in range(n)]
depth = [0] * n
for v in range(1, n):
    depth[v] = depth[parent[v]] + 1
up = [parent]
for _ in range(n.bit_length()):
    prev = up[-1]
    up.append([prev[prev[u]] for u in range(n)])
scale = 3
def ascend(u, distance):
    for bit in range(len(up)):
        if distance >> bit & 1:
            u = up[bit][u]
    return u
def lca(u, v):
    if depth[u] < depth[v]:
        u, v = v, u
    u = ascend(u, depth[u] - depth[v])
    if u == v:
        return u * scale
    for bit in range(len(up) - 1, -1, -1):
        if up[bit][u] != up[bit][v]:
            u, v = up[bit][u], up[bit][v]
    return parent[u] * scale
print(lca(n - 1, n - 2), lca(5, 6), lca(0, n - 1))
scale = 5
print(lca(n - 1, n - 2))
depth = [0] * n
print(lca(3, 4))
'''

# Module text read by a recursive function, rebound between calls.
TEXT = '''def count(lo, hi):
    if hi - lo <= 1:
        return 1 if text[lo] == 'a' else 0
    mid = (lo + hi) // 2
    return count(lo, mid) + count(mid, hi)
original = input()
text = original
first = count(0, len(text))
text = original[::-1] + 'aa'
print(first, count(0, len(text)), text[-3:])
'''

# Every program still matches CPython, through either path.
OTHERS = (
    # The function writes module data.
    'data = [1, 2, 3]\ndef bump(i):\n    data[i] += 1\n    return data[i]\nprint(bump(0), bump(0), data)\n',
    # The name is bound only after the first call.
    'def show():\n    return limit + 1\ntry:\n    print(show())\nexcept NameError as error:\n    print(error)\nlimit = 4\nprint(show())\n',
    # A caller local shares the name of the callee's module read.
    'total = 10\ndef inner():\n    return total * 2\ndef outer(k):\n    total = k\n    return inner() + total\nprint(outer(3), outer(5))\n',
    # A global statement rebinds the module name.
    'count = 0\ndef step():\n    global count\n    count += 1\n    return count\ndef peek():\n    return count\nstep()\nprint(peek(), step(), peek())\n',
    # Lists passed explicitly and read implicitly at once.
    'base = [5, 6, 7]\ndef pick(row, i):\n    return row[i] + base[i]\nprint(pick(base, 1), pick([1, 1, 1], 2))\n',
)


class ImplicitModuleReadSelection(unittest.TestCase):
    def lowered(self, source):
        result = transpile(source, TranspileOptions(license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        return result.rust_source

    def test_read_only_module_data_uses_the_scalar_path(self):
        source = self.lowered(TREE)
        self.assertNotIn('ClassScope', source)
        self.assertIn('native_global_0', source)

    def test_imported_names_stay_static_references(self):
        source = ('import sys\nfrom collections import deque\ndef read():\n    return int(sys.stdin.readline())\n'
                  'def twice():\n    q = deque([read()])\n    return read() + q[0]\nprint(twice())\n')
        lowered = self.lowered(source)
        self.assertNotIn('ClassScope', lowered)
        self.assertNotIn('native_global_0', lowered)

    def test_module_text_is_an_implicit_argument(self):
        source = self.lowered(TEXT)
        self.assertNotIn('ClassScope', source)
        self.assertIn('native_global_0: NativeText', source)

    def test_writes_from_functions_keep_namespace_frames(self):
        self.assertIn('ClassScope', self.lowered(OTHERS[3]))


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ImplicitModuleReadExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        self.compare(TREE, ('13\n', '2\n'))
        self.compare(TEXT, ('banana\n', 'b\n'))
        for source in OTHERS:
            with self.subTest(source=source):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
