"""frozenset construction, membership, display, iteration and comparisons match CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''start = (0, 1)
visited = frozenset((start,))
print(start in visited, (1, 1) in visited, len(visited))
empty = frozenset()
print(empty, len(empty), frozenset([3, 1, 3]), bool(empty))
print(visited, sorted(frozenset({5, 2})))
for x in frozenset((7,)):
    print(x)
print(frozenset({1, 2}) == {1, 2}, frozenset([1]) <= {1, 2}, frozenset([1, 9]) < {1})
print(frozenset([1]).issubset({1, 2}), frozenset([3]).isdisjoint({1}), frozenset("ab") >= {"a"})
print(frozenset(range(int(input()))))
'''

# The same statements inside a function.
FUNCTION = "def main():\n" + "".join("    " + line + "\n" for line in PROGRAM.splitlines()) + "main()\n"

# Mutation and new-set results keep a positioned diagnostic instead of a set result.
REJECTED = ('a = frozenset([1])\nprint(a | {2})\n', 'a = frozenset([1])\na.add(2)\nprint(a)\n')


class FrozenSets(unittest.TestCase):
    def compare(self, program):
        result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', program], input='4\n', capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input='4\n', capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)

    def test_module_and_function(self):
        self.compare(PROGRAM)
        self.compare(FUNCTION)

    def test_unimplemented_results_are_rejected(self):
        for program in REJECTED:
            with self.subTest(program=program):
                result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer='i64'))
                self.assertFalse(result.success)


if __name__ == '__main__':
    unittest.main()
