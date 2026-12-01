"""Programs that an exemption moved to the scalar path, but that the scalar
path cannot lower, still convert through the frame path."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


SOURCE = '''grid = [[1, 2], [3, 4]]
grid[0], grid[1] = grid[1], grid[0]
left = [0] * 3
right = [0] * 3
for i in range(3):
    left[i] += i
    right[2 - i] += 2 - i
print(grid, left != right, left == right)
'''


class RelaxedFrameFallback(unittest.TestCase):
    def test_conversion_succeeds_in_every_integer_mode(self):
        for integer in ('i64', 'i128', 'bigint'):
            with self.subTest(integer=integer):
                result = transpile(SOURCE, TranspileOptions(license='none', integer=integer))
                self.assertTrue(result.success, result.diagnostics)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class RelaxedFrameFallbackExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_program_matches_cpython(self):
        self.compare(SOURCE)


if __name__ == '__main__':
    unittest.main()
