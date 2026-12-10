"""List rich comparisons outside typed frames route to the class-frame comparator."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile
from tests import test_native_frame_tuple_comparison as frame_comparisons


CASES = (
    ('i64', '', 'print([1] == [1])\n'),
    ('i64', '', 'print([1] < [2])\n'),
    ('i64', '3\n', 'n = int(input())\nprint([1] == [1], [n] < [2], [1, 2] <= [1, n], [[1]] == [[1]], [1.5] != [1.5], [n] == [n, 1], [3] > [2, 9])\n'),
    ('bigint', '1\n', 'n = int(input())\nprint([1] == [1], [n] < [2], [1, 2] <= [1, n], [[1]] == [[1]], [1.5] != [1.5], [n] == [n, 1], [3] > [2, 9])\n'),
)

ORDERING_ERRORS = '''print([1, "a"] < [2, 3], [1, "a"] <= [2, 3], [2, "a"] > [1, 3])
print([] < ["a"], ["a"] > [], [1, 2] <= [1, 2, 3])
try:
    print([([1, "a"],)] >= [([1, 2],)])
except TypeError as error:
    print(str(error))
try:
    print(tuple([1]) > [1])
except TypeError as error:
    print(str(error))
try:
    print([1.0] <= (1.0,))
except TypeError as error:
    print(str(error))

class Trap:
    def __lt__(self, other):
        print("unexpected item comparison")
        return False

try:
    print([Trap()] < (1,))
except TypeError as error:
    print(str(error))
'''

CHAINED_ORDERING = '''def mark(label, value):
    print(label)
    return value

try:
    print(mark("left", ["a"]) < mark("middle", [2]) < mark("unexpected", [99]))
except TypeError as error:
    print(str(error))
print("after")
'''


class ListComparisons(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_catchable_ordering_errors_and_short_circuit(self):
        for source in (ORDERING_ERRORS, CHAINED_ORDERING):
            with self.subTest(source=source.splitlines()[0]):
                frame_comparisons.FrameTupleComparisonExecutionTests.exercise(self, source, '')


if __name__ == '__main__':
    unittest.main()
