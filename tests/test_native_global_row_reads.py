"""Module lists of rows read from functions, and return tuples that move a local list."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


TREE = '''n = int(input())
graph = [[] for _ in range(n)]
for _ in range(n - 1):
    u, v, cost = map(int, input().split())
    graph[u].append((v, cost))
    graph[v].append((u, cost))

def traverse(start):
    distance = [-1] * n
    parent = [-1] * n
    distance[start] = 0
    stack = [start]
    while stack:
        u = stack.pop()
        for v, cost in graph[u]:
            if distance[v] == -1:
                distance[v] = distance[u] + cost
                parent[v] = u
                stack.append(v)
    farthest = start
    for v in range(n):
        if distance[v] > distance[farthest]:
            farthest = v
    return farthest, parent, distance[farthest]

start, _, _ = traverse(0)
finish, parent, length = traverse(start)
path = []
current = finish
while current != -1:
    path.append(current)
    current = parent[current]
print(length, len(path))
print(" ".join(map(str, path)))
'''

# (source, stdin, scalar path expected)
CASES = (
    (TREE, '5\n0 1 3\n1 2 4\n1 3 1\n3 4 9\n', True),
    (TREE, '1\n', True),
    # A function that appends to a row while the module walks that row.
    ('rows = [[1], [2]]\n'
     'def grow(i):\n    rows[i].append(len(rows[i]))\n'
     'for x in rows[0]:\n    if x < 4:\n        grow(0)\n    print(x)\n'
     'print(rows)\n', '', None),
    # A function walking a row calls a source function that writes the rows.
    ('rows = [[1, 2], [3]]\n'
     'def push(i):\n    rows[i].append(9)\n'
     'def walk(i):\n    total = 0\n    for x in rows[i]:\n        total += x\n        if x < 3:\n            push(1)\n    return total\n'
     'print(walk(0), walk(1), rows)\n', '', None),
    # Reading the rows before the module binds them raises NameError.
    ('def first(i):\n    return rows[i][0]\n'
     'try:\n    print(first(0))\nexcept NameError:\n    print("unbound")\n'
     'rows = [[4], [5]]\nprint(first(1))\n', '', None),
    # Two bindings of the module name keep the shared rows.
    ('rows = [[1], [2]]\n'
     'def first(i):\n    return rows[i][0]\n'
     'print(first(1))\nrows = [[7]]\nprint(first(0))\n', '', None),
    # A computed return field reads the moved list after its move in Rust order.
    ('def make(n):\n    values = [i * i for i in range(n)]\n    return values, values[-1], len(values)\n'
     'a, b, c = make(4)\nprint(a, b, c)\n', '', None),
    # A computed return field that is itself a row keeps the shared tuple.
    ('table = [[1, 2], [3, 4]]\n'
     'def pick(i):\n    mark = [i]\n    return mark, table[i]\n'
     'm, row = pick(1)\nrow.append(5)\nprint(m, row, table)\n', '', None),
    # Integer fields computed from a moved integer local.
    ('def scan(values):\n    best = 0\n    seen = [0] * len(values)\n'
     '    for i, x in enumerate(values):\n        seen[i] = x\n        if x > values[best]:\n            best = i\n'
     '    return best, seen, values[best] * 2\n'
     'print(*scan([3, 9, 2]))\n', '', None),
)


class GlobalRowReads(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc') and shutil.which('python3.14'), 'rustc and python3.14 are required')
    def test_cases(self):
        for index, (source, stdin, scalar) in enumerate(CASES):
            for integer in ('i64', 'bigint'):
                with self.subTest(index=index, integer=integer):
                    expected = subprocess.run(['python3.14', '-c', source], input=stdin, capture_output=True,
                                              text=True, timeout=60)
                    result = transpile(source, TranspileOptions(license='none', integer=integer))
                    self.assertTrue(result.success, result.diagnostics)
                    if scalar is not None and integer == 'i64':
                        self.assertEqual('class_function' not in result.rust_source, scalar)
                    directory = Path(tempfile.mkdtemp())
                    try:
                        (directory / 'main.rs').write_text(result.rust_source)
                        built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'],
                                               cwd=directory, capture_output=True, text=True, timeout=600)
                        self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                        actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True,
                                                text=True, timeout=60)
                    finally:
                        shutil.rmtree(directory)
                    self.assertEqual((actual.stdout, actual.returncode), (expected.stdout, expected.returncode),
                                     actual.stderr)


if __name__ == '__main__':
    unittest.main()
