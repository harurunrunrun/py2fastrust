"""Fresh rows of scalar tuples (adjacency lists) also use unique vector storage."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


ADJACENCY = '''n = 6
g = [[] for _ in range(n)]
edges = [(0, 1, 4), (0, 2, 1), (2, 1, 2), (1, 3, 5), (2, 3, 8), (3, 4, 3), (4, 5, 1), (5, 0, 7)]
for a, b, c in edges:
    g[a].append((b, c))
    g[b].append((a, c * 2))
total = 0
for v in range(n):
    for to, cost in g[v]:
        total += to * cost
    print(v, len(g[v]), g[v][0] if g[v] else None, not g[v], g[v][-1][1])
print(total)
'''


class UniqueTupleRowSelection(unittest.TestCase):
    def shared(self, source):
        result = transpile(source, TranspileOptions(license='none'))
        self.assertTrue(result.success, result.diagnostics)
        return 'native_shared_list(' in result.rust_source

    def test_fresh_tuple_rows_have_owned_storage(self):
        self.assertFalse(self.shared(ADJACENCY))

    def test_escaping_or_mutated_tuple_rows_keep_shared_storage(self):
        for source in (
                'g=[[] for _ in range(2)]\nrow=g[0]\nrow.append((1,2))\nprint(g)\n',
                'g=[[] for _ in range(2)]\ng[0].append((1,2))\nfor a,b in g[0]:\n g[0].append((a,b))\n break\nprint(g)\n',
                'g=[[(1,2)]]*2\ng[0].append((3,4))\nprint(g)\n'):
            with self.subTest(source=source):
                self.assertTrue(self.shared(source))


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class UniqueTupleRowExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_adjacency_lists_match_cpython(self):
        self.compare(ADJACENCY)

    def test_rows_holding_tuples_with_lists_match_cpython(self):
        self.compare('g=[[] for _ in range(2)]\nitem=[5]\ng[0].append((1,item))\nitem.append(6)\nprint(g,g[0][0][1] is item)\n')


if __name__ == '__main__':
    unittest.main()
