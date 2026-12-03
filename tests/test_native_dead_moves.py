"""A list handed over by `target = source` with a dead source keeps Python semantics."""
import ast
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile
from py2fastrust.native_dead_moves import dead_sources


# The power-iteration shape: a fresh list per step replaces the previous one.
STEPS = '''def main():
    n = int(input())
    vector = [i + 1 for i in range(n)]
    total = []
    for step in range(4):
        s = 0
        for x in vector:
            s = (s + x * (step + 1)) % 1000003
        total.append(s)
        next_vector = [0] * n
        for i in range(n):
            next_vector[i] = (vector[i] * 3 + vector[(i + 1) % n]) % 1000003
        vector = next_vector
    print(total, vector)


main()
'''

# The same shape at module level, with a break leaving the outer loop.
MODULE_STEPS = '''n = 5
vector = [1] * n
for attempt in range(3):
    for step in range(3):
        nxt = [0] * n
        for i in range(n):
            nxt[i] = vector[i] + vector[(i + step) % n]
        vector = nxt
    if vector[0] > 20:
        break
print(attempt, vector)
'''

# Sources that stay live: each must keep both names on one list.
LIVE = '''def main():
    keep = None
    for i in range(3):
        cur = [i] * 2
        if i == 0:
            keep = cur
        cur[1] = 9
    print(keep, cur)
    b = [1]
    while len(b) < 4:
        if len(b) > 2:
            a = b
            break
        b = b + [len(b)]
    b.append(7)
    print(a, b)
    prev = [0]
    for i in range(3):
        cur2 = [i]
        old = prev
        prev = cur2
        cur2.append(i)
    print(old, prev, cur2, prev is cur2)


main()
'''


def moved(source):
    tree = ast.parse(source)
    found = dead_sources(tree)
    return sorted(ast.unparse(node) for node in ast.walk(tree) if id(node) in found)


class DeadSourceAnalysis(unittest.TestCase):
    def test_power_step_source_is_dead(self):
        self.assertEqual(moved(STEPS), ['vector = next_vector'])
        self.assertEqual(moved(MODULE_STEPS), ['vector = nxt'])

    def test_later_reads_keep_the_source_live(self):
        cases = {
            'after_loop': 'a=[1]\nfor i in range(3):\n    b=[i]\n    a=b\nprint(b)\n',
            'next_iteration': 'b=[0]\nfor i in range(3):\n    a=b\n    b.append(i)\n',
            'break_path': 'b=[1]\nwhile len(b)<5:\n    if len(b)>2:\n        a=b\n        break\n    b=[2]\nprint(b)\n',
            'continue_path': 'b=[1]\nfor i in range(3):\n    if i:\n        a=b\n        continue\n    b=[2]\n    print(b)\n',
            'zero_iterations': 'b=[0]\na=b\nfor j in range(0):\n    b=[j]\nprint(b)\n',
            'inner_break': 'b=[0]\nfor i in range(3):\n    a=b\n    for j in range(2):\n        if j==0:\n            break\n        b=[j]\n    print(b)\n',
            'one_branch': 'b=[1]\na=b\nif len(a)>0:\n    b=[2]\nprint(b)\n',
            'global_reader': 'def g():\n    return b\nb=[1]\na=b\nb=[2]\nprint(g())\n',
            'closure': 'def f():\n    b=[1]\n    a=b\n    h=lambda:b\n    b=[2]\n    return h\n',
            'try_body': 'def f():\n    b=[1]\n    try:\n        a=b\n        b=[2]\n    except ValueError:\n        print(b)\n',
            'namespace': 'def f():\n    b=[1]\n    a=b\n    print(locals())\n    b=[2]\n',
            'nonlocal': 'def f():\n    b=[1]\n    def g():\n        nonlocal b\n        b=[3]\n    a=b\n    g()\n    return b\n',
        }
        for name, source in cases.items():
            with self.subTest(name):
                self.assertEqual(moved(source), [])

    def test_both_branches_and_returns_end_the_source(self):
        self.assertEqual(moved('b=[1]\na=b\nif len(a)>0:\n    b=[2]\nelse:\n    b=[3]\nprint(b)\n'), ['a = b'])
        self.assertEqual(moved('def f():\n    b=[1]\n    a=b\n    if a:\n        return a\n    b=[2]\n    return b\n'), ['a = b'])


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class DeadMoveExecution(unittest.TestCase):
    def check(self, source, data=''):
        result = transpile(source, TranspileOptions(integer='i64', arithmetic='python', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        with tempfile.TemporaryDirectory(prefix='pytors-dead-move-') as directory:
            path = Path(directory) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            self.assertNotIn('warning', built.stderr)
            actual = subprocess.run([str(path.with_suffix(''))], input=data, capture_output=True, text=True, timeout=30)
        expected = subprocess.run([sys.executable, '-c', source], input=data, capture_output=True, text=True, timeout=30)
        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)
        return result.rust_source

    def test_step_lists_move_without_shared_storage(self):
        rust = self.check(STEPS, '6\n')
        self.assertIn('std::mem::take', rust)
        self.assertNotIn('NativeSharedList<', rust)

    def test_module_steps_with_break(self):
        rust = self.check(MODULE_STEPS)
        self.assertIn('std::mem::take', rust)

    def test_live_sources_keep_identity(self):
        self.check(LIVE)

    def test_parameter_sources_stay_with_the_caller(self):
        self.check('def f(xs):\n    alias = xs\n    return sum(alias)\n\n\ndef g(xs):\n    alias = xs\n    alias.append(3)\n    return len(alias)\n\n\na = [1, 2]\nprint(f(a), g(a), a)\n')


if __name__ == '__main__':
    unittest.main()
