"""Read-only lists of scalar lists borrowed across loops keep Python read semantics."""
import shutil
import unittest

import test_native_lambda_callbacks as helpers


CASES = {
    'product_into_private_matrix': '''MOD = 1000003
def multiply(a, b):
    n = len(a)
    c = [[0] * n for _ in range(n)]
    for i in range(n):
        for k in range(n):
            x = a[i][k]
            for j in range(n):
                c[i][j] = (c[i][j] + x * b[k][j]) % MOD
    return c
a = [[(i * 7 + j * 3) % 11 - 5 for j in range(6)] for i in range(6)]
r = multiply(a, a)
r = multiply(r, a)
for row in r:
    print(*row)
''',
    'negative_indices_and_sums': '''def corners(grid, steps):
    total = 0
    for s in range(steps):
        total += grid[-1][-1 - s] * grid[s][0] - grid[-s - 1][s]
    return total
grid = [[i * 10 + j for j in range(5)] for i in range(5)]
print(corners(grid, 5), corners(grid, 0))
''',
    'row_index_error': '''def walk(grid, rows):
    total = 0
    for i in range(rows):
        total += grid[i][0]
    return total
grid = [[1, 2], [3, 4]]
print(walk(grid, 2))
try:
    walk(grid, 3)
except IndexError as error:
    print("IndexError", error)
''',
    'column_index_error': '''def walk(grid, columns):
    total = 0
    for j in range(columns):
        total += grid[1][j]
    return total
grid = [[1, 2], [3]]
print(walk(grid, 1))
try:
    walk(grid, 2)
except IndexError as error:
    print("IndexError", error)
''',
    'captured_lists_in_closure_loops': '''def build(n):
    data = [i * 3 % 7 for i in range(n)]
    out = [0] * n
    def scan(k):
        for i in range(n):
            out[i] = data[(i + k) % n] * 2 - out[i]
        total = 0
        for i in range(n):
            total += out[i]
        return total
    return scan(1), scan(5), out
print(build(9))
''',
    'captured_matrix_in_closure': '''def run(grid):
    size = len(grid)
    def trace(shift):
        total = 0
        for i in range(size):
            total += grid[i][(i + shift) % size]
        return total
    return [trace(s) for s in range(size)]
print(run([[r * 4 + c for c in range(4)] for r in range(4)]))
''',
    'captured_list_bound_late': '''def outer(count):
    def inner():
        total = 0
        for i in range(count):
            total += late[i]
        return total
    print(inner() if count == 0 else "skip")
    late = [5, 6, 7]
    print(inner())
    try:
        del late
        print(inner())
    except NameError as error:
        print("NameError", error)
outer(0)
outer(2)
''',
}


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeMatrixAccessRegionTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_reads_match_cpython(self):
        for name, source in CASES.items():
            with self.subTest(name=name):
                self.exercise(source, '')


if __name__ == '__main__':
    unittest.main()
