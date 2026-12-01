"""An instance list field indexed by a value that may not be an int keeps the
general attribute-then-index path and its Python errors."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


SOURCE = '''class Table:
    def __init__(self, n):
        self.cells = [0] * n
    def get(self, key):
        return self.cells[key]
    def put(self, key, value):
        self.cells[key] = value
def choose(flag):
    return 1 if flag else (0, 1)
table = Table(3)
table.put(choose(True), 5)
print(table.get(choose(True)), table.cells)
try:
    print(table.get(choose(False)))
except TypeError as error:
    print("TypeError", error)
try:
    table.put(choose(False), 7)
except TypeError as error:
    print("TypeError", error)
'''


class FieldListUnionIndex(unittest.TestCase):
    def test_conversion_succeeds(self):
        for integer in ('i64', 'i128'):
            with self.subTest(integer=integer):
                result = transpile(SOURCE, TranspileOptions(license='none', integer=integer))
                self.assertTrue(result.success, result.diagnostics)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class FieldListUnionIndexExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_program_matches_cpython(self):
        self.compare(SOURCE)


if __name__ == '__main__':
    unittest.main()
