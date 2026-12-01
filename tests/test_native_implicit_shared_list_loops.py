"""Module lists that functions both read and mutate are passed to those
functions as shared lists; loops inside the callees index, store into and pop
from them repeatedly without moving the shared handle."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


PROGRAM = '''parent = list(range(12))
pending = []
size = [1] * 12
def find(x):
    root = x
    while parent[root] != root:
        root = parent[root]
    while parent[x] != root:
        following = parent[x]
        parent[x] = root
        x = following
    return root
def drain(limit):
    total = 0
    pending.append(limit)
    while pending:
        value = pending.pop()
        total += value
        if value > 1:
            pending.append(value // 2)
            size[value % 12] += 1
    return total
def unite(a, b):
    a = find(a)
    b = find(b)
    if a != b:
        parent[a] = b
        size[b] += size[a]
    return drain(a + b)
results = []
for i in range(11):
    results.append(unite(i, (i * 5) % 12))
print(results)
print(parent, size, [find(i) for i in range(12)])
'''


class ImplicitSharedListLoopSelection(unittest.TestCase):
    def test_uses_the_scalar_path(self):
        for integer in ('i64', 'i128'):
            with self.subTest(integer=integer):
                result = transpile(PROGRAM, TranspileOptions(integer=integer, license='none', arithmetic='python'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertNotIn('ClassScope', result.rust_source)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ImplicitSharedListLoopExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_program_matches_cpython(self):
        self.compare(PROGRAM)


if __name__ == '__main__':
    unittest.main()
