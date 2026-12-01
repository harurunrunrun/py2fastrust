"""Functions that read or update a main-module integer dict borrow it mutably
as an implicit call argument on the scalar path; lists that nested calls
allocate move out of every enclosing call without shared storage."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


MEMO = '''cache = {0: 1, 1: 1}
def step(n):
    if n in cache:
        return cache[n]
    cache[n] = (cache[n - 1] + cache[n - 2]) % 1000003
    return cache[n]
def fill(n):
    total = 0
    for i in range(2, n + 1):
        total += step(i)
    return total + len(cache)
print(fill(30), fill(40))
print(len(cache))
print(cache[25], sorted(cache)[:3])
'''

# Each program still matches CPython, through either path.
OTHERS = (
    # The caller iterates the dict while the callee updates it.
    'seen = {1: 2}\ndef put(k):\n    seen[k] = k * 3\nfor key in seen:\n    put(key)\nprint(seen)\n',
    # The dict is read in the same expression that calls the updating function.
    'memo = {}\ndef note(k):\n    memo[k] = k + 1\n    return k\nmemo[0] = 5\nprint(memo[note(0)], memo)\n',
    # The dict is also passed explicitly.
    'table = {2: 4}\ndef copy(d, k):\n    table[k] = d.get(k, 0) + 1\n    return len(table)\nprint(copy(table, 2), copy(table, 3), table)\n',
    # The callee changes the size the caller knew.
    'counts = {1: 1, 2: 2}\ndef extend(k):\n    counts[k] = k\nprint(len(counts))\nextend(9)\nprint(len(counts), counts)\n',
)

NESTED_RETURN = '''def build(n):
    values = [i * i for i in range(n)]
    return values[:n - 1]
def middle(n):
    return build(n)
def outer(n):
    first = middle(n)
    second = middle(n + 1)
    total = 0
    for i in range(len(first)):
        total += first[i] * second[i]
    first[0] = total
    return first
print(outer(5), outer(3))
'''


class ImplicitModuleDictSelection(unittest.TestCase):
    def lowered(self, source, integer='i64'):
        result = transpile(source, TranspileOptions(integer=integer, license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        return result.rust_source

    def test_updated_module_dict_uses_the_scalar_path(self):
        for integer in ('i64', 'i128'):
            with self.subTest(integer=integer):
                source = self.lowered(MEMO, integer)
                self.assertNotIn('ClassScope', source)
                self.assertIn('native_global_0: &mut NativeDict', source)

    def test_lists_from_nested_calls_stay_unique(self):
        source = self.lowered(NESTED_RETURN)
        self.assertNotIn('native_shared_list(', source)
        self.assertNotIn('ClassScope', source)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ImplicitModuleDictExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in (MEMO, NESTED_RETURN, *OTHERS):
            with self.subTest(source=source):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
