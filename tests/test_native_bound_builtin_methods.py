"""Bound list and random.Random methods read as values keep their receiver."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


LIST_METHODS = '''def main():
    a = []
    ap = a.append
    for i in range(5):
        ap(i * i)
    pop = a.pop
    print(a, pop(), pop(0), a)
    rows = [[1]]
    push = rows.append
    push([2, 3])
    rows[1].append(4)
    count = rows.count
    print(rows, count([1]), count([2, 3, 4]))
    extend = a.extend
    extend(range(3))
    insert = a.insert
    insert(1, 7)
    print(a, a.index(2), a.copy() is a)
    try:
        ap()
    except TypeError as e:
        print("TypeError", e)
    try:
        pop(1, 2)
    except TypeError as e:
        print("TypeError", e)
    try:
        [].pop()
    except IndexError as e:
        print("IndexError", e)
main()
values = []
add = values.append
for i in range(4):
    add(str(i))
print(values)
def grow(xs):
    push = xs.append
    push(len(xs))
    return xs
print(grow([1, 2]), grow([]))
'''

RANDOM_METHODS = '''import random
def main():
    rng = random.Random(5)
    rand = rng.random
    randrange = rng.randrange
    shuffle = rng.shuffle
    xs = list(range(10))
    total = 0.0
    for _ in range(1000):
        total += rand()
    shuffle(xs)
    print(round(total, 6), randrange(10), randrange(3, 50, 7), xs, rng.random())
    choice = rng.choice
    print(choice(xs), choice([1.5, 2.5]), rng.randint(1, 6))
    try:
        rand(1)
    except TypeError as e:
        print("TypeError", e)
main()
'''


class BoundBuiltinMethods(unittest.TestCase):
    def compare(self, source):
        result = transpile(source, TranspileOptions(license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)
        self.assertEqual(actual.returncode, expected.returncode, actual.stderr)

    def test_list_methods(self):
        self.compare(LIST_METHODS)

    def test_random_methods(self):
        self.compare(RANDOM_METHODS)


if __name__ == '__main__':
    unittest.main()
