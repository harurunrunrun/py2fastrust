"""Class-path indexes take a short in-range path; other indexes keep Python's rules."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


MATRIX = '''class Box:
    pass
def total(a, b, n):
    s = 0
    for i in range(n):
        for k in range(n):
            x = a[i][k]
            for j in range(n):
                s = (s + x * b[k][j] - a[i - n][j - n]) % 1000003
    return s
def probe(a, i, j):
    try:
        return a[i][j]
    except IndexError as error:
        return str(error)
def store(a, i, v):
    try:
        a[i] = v
        return a
    except IndexError as error:
        return str(error)
n = 4
a = [[i * n + j for j in range(n)] for i in range(n)]
b = [[(i + 2) * (j + 3) for j in range(n)] for i in range(n)]
print(total(a, b, n), total(b, a, n))
for i, j in ((0, 0), (3, 3), (-1, -4), (-4, 1), (4, 0), (0, 4), (-5, 0), (0, -5), (2 ** 62, 0), (-2 ** 62, 1)):
    print(probe(a, i, j))
row = [1, 2, 3]
for i in (0, 2, -1, -3, 3, -4, 2 ** 63 - 1):
    print(store(row, i, i))
'''


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeClassIndexPathTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_indexes_match_cpython(self):
        self.exercise(MATRIX)

    def test_in_range_offsets_and_region_rows_skip_slow_paths(self):
        result = transpile(MATRIX, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        source = result.rust_source
        self.assertIn('ClassScope', source)
        self.assertIn('fn class_index_slow(', source)
        self.assertIn('.try_borrow_unguarded()}.expect("already mutably borrowed")', source)


if __name__ == '__main__':
    unittest.main()
