"""Direct dictionary probes hash equivalent tuple layouts consistently."""

import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from tests import test_native_tuple_keys as keys


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class CrossLayoutDictLookupTests(unittest.TestCase):
    setUpClass = classmethod(keys.NativeTupleKeyTests.setUpClass.__func__)
    tearDownClass = classmethod(keys.NativeTupleKeyTests.tearDownClass.__func__)
    differential = keys.NativeTupleKeyTests.differential

    def assert_ordinary(self, source):
        result = transpile(source, TranspileOptions(license='none', compact=False))
        self.assertTrue(result.success, result.diagnostics)
        self.assertIn('native_var_', result.rust_source)
        self.assertNotIn('class_scope', result.rust_source)
        return result.rust_source

    def test_runtime_query_against_fixed_keys(self):
        source = """n = int(input())
key = tuple(range(n))
data = {(0, 1): 5, (2, 3): 8}
empty = {(): 7}
nested = {((0, 1),): 9}
print(data.get(key, -1), key in data, key not in data)
print(empty.get(key, -1), nested.get((key,), -1))
"""
        self.assert_ordinary(source)
        self.differential(source, ("0\n", "1\n", "2\n", "3\n"))

    def test_fixed_query_hashes_as_a_borrowed_runtime_key(self):
        source = """key = tuple(range(int(input())))
data = {key: 5}
print(data.get((False, True), -1), (0, 1) in data, () in data)
"""
        self.assertIn('.get_slice(', self.assert_ordinary(source))
        self.differential(source, ("0\n", "1\n", "2\n", "3\n"), modes=("i64", "bigint"))

    def test_subscription_preserves_hits_and_missing_keys(self):
        source = """key = tuple(range(int(input())))
data = {(0, 1): 5}
print('before')
print(data[key])
"""
        self.assert_ordinary(source)
        self.differential(source, ("0\n", "2\n", "3\n"), modes=("i64", "bigint"))
        framed = """key = tuple(range(int(input())))
data = {(0, 1): 5}
try:
    print(data[key])
except KeyError as error:
    print(str(error))
"""
        self.differential(framed, ("0\n", "2\n", "3\n"), modes=("i64", "bigint"))


if __name__ == '__main__':
    unittest.main()
