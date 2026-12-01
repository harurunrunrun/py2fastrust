"""Nested functions that never escape run as lifted scalar functions: they
read the enclosing bindings current at each call, mutate shared lists and
call each other, exactly as CPython closures do."""
import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from py2fastrust.frontend import build_program
from py2fastrust.native_frame_selection import select_frames
import test_native_mapping_mutations as execution


LIFTED = ('def main():\n    n = 10\n    P = list(range(n))\n    def find(x):\n        while P[x] != x:\n            P[x] = P[P[x]]\n            x = P[x]\n        return x\n    def union(a, b):\n        a = find(a)\n        b = find(b)\n        if a != b:\n            P[a] = b\n    for i in range(0, n - 1, 2):\n        union(i, i + 1)\n    print(sum(1 for i in range(n) if find(i) == i))\nmain()\n', 'import sys\nLIMIT = 7\ndef main():\n    data = sys.stdin.read().split()\n    n = int(data[0])\n    parent = list(range(n))\n    size = [1] * n\n    scale = 2\n    def find(x):\n        while parent[x] != x:\n            parent[x] = parent[parent[x]]\n            x = parent[x]\n        return x\n    def unite(a, b):\n        a = find(a)\n        b = find(b)\n        if a == b:\n            return False\n        if size[a] < size[b]:\n            t = a\n            a = b\n            b = t\n        parent[b] = a\n        size[a] += size[b]\n        return True\n    def weight(x):\n        return size[find(x)] * scale + LIMIT\n    merged = 0\n    for i in range(1, len(data) - 1, 2):\n        if unite(int(data[i]), int(data[i + 1])):\n            merged += 1\n        scale += 1\n    print(merged, [weight(i) for i in range(n)], scale)\nmain()\n', 'def outer(values):\n    total = 0\n    step = 1\n    def add(i):\n        return values[i] * step + total\n    out = []\n    for i in range(len(values)):\n        out.append(add(i))\n        step += 1\n        total += out[-1]\n    def depth(k):\n        if k == 0:\n            return total\n        return depth(k - 1) + 1\n    out.append(depth(5))\n    return out\nprint(outer([3, 1, 4, 1, 5]))\n', 'def run(items):\n    def pick(i):\n        return items[i] * 2\n    print(pick(0))\n    print(pick(5))\nrun([1, 2, 3])\n')

FRAMED = ('def make(k):\n    def add(x):\n        return x + k\n    return add\nprint(make(3)(4))\n', 'def counter():\n    count = 0\n    def bump():\n        nonlocal count\n        count += 1\n        return count\n    bump()\n    return bump()\nprint(counter())\n')


class LiftedClosureSelection(unittest.TestCase):
    def test_lifted_closures_use_the_scalar_path(self):
        for source in LIFTED:
            selection = select_frames(build_program(source, 'closure.py').main)
            self.assertFalse(selection.required, selection.reasons)
            self.assertIn('lexical closure environments', selection.relaxed)
            for integer in ('i64', 'i128'):
                with self.subTest(source=source.splitlines()[0], integer=integer):
                    result = transpile(source, TranspileOptions(integer=integer, license='none', arithmetic='python'))
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertNotIn('ClassScope', result.rust_source)

    def test_escaping_or_nonlocal_closures_keep_frames(self):
        for source in FRAMED:
            selection = select_frames(build_program(source, 'closure.py').main)
            self.assertIn('lexical closure environments', selection.reasons)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class LiftedClosureExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in (*LIFTED, *FRAMED):
            with self.subTest(source=source.splitlines()[0]):
                self.compare(source, ('5 0 1 2 3 1 3 4 4\n',))


if __name__ == '__main__':
    unittest.main()
