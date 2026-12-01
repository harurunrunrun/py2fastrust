"""A shared row binding carried through an if/else join inside nested loops is
cloned, not moved, so the enclosing loop can transfer it again."""
import shutil
import unittest

import test_native_mapping_mutations as execution


PROGRAM = 'n = 3\nsize = 8\nranked = [[0] * size for _ in range(n + 1)]\nfor mask in range(size):\n    ranked[mask.bit_count()][mask] = mask + 1\nfor bit in range(n):\n    step = 1 << bit\n    for mask in range(size):\n        if mask & step:\n            for row in ranked:\n                row[mask] = (row[mask] + row[mask ^ step]) % 97\nprint(ranked)\nfor row in ranked:\n    row[0] += len(row)\n    row[-1] = sum(row) % 10\nprint(ranked)\n'

FUNCTION = 'def run(n):\n    t = [[i] * 3 for i in range(n)]\n    for k in range(3):\n        for i in range(n):\n            if (i + k) % 2:\n                for row in t:\n                    row[k] += i\n    print(t, row)\n    return len(t)\nprint(run(4))\n'


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class SharedRowEdgeMoveTests(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in (PROGRAM, FUNCTION):
            with self.subTest(function=source is FUNCTION):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
