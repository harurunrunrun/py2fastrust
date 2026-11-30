"""Module integer constants, wide-integer division fast paths, text joins and deep unwinding."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
from py2fastrust.rust_cleanup import strip_redundant_blocks
import test_native_lambda_callbacks as helpers


CASES = {
    'settled_constant_in_methods': '''MOD = 998244353
class Acc:
    def __init__(self):
        self.total = 0
    def add(self, value):
        self.total = (self.total + value * value) % MOD
        return self
def scaled(x):
    return x * 3 % MOD
acc = Acc()
for i in range(1, 50000, 997):
    acc.add(i * 123456789)
print(acc.total, scaled(MOD - 1), MOD)
''',
    'rebound_constant_stays_dynamic': '''LIMIT = 7
class Box:
    def __init__(self):
        self.seen = []
    def look(self):
        self.seen.append(LIMIT)
        return self
def bump():
    global LIMIT
    LIMIT = 11
box = Box().look()
bump()
box.look()
print(box.seen)
''',
    'constant_read_before_binding': '''def early():
    return BASE + 1
class Holder:
    def __init__(self):
        self.value = 1
try:
    print(early())
except NameError as error:
    print("NameError", error)
BASE = 40
print(early(), Holder().value)
''',
    'plain_functions_read_constants': '''MOD = 998244353
NEG = -17
def square(x):
    return x * x % MOD
def total(n):
    s = 0
    for i in range(n):
        s = (s + square(i) + NEG) % MOD
    return s
def shadow():
    MOD = 3
    return MOD
def nested(n):
    def inner(k):
        return k * NEG % MOD
    return sum(inner(i) for i in range(n)) + (lambda v: v % MOD)(MOD + 5)
def declared():
    global MOD
    return MOD // 2
def bounded():
    return [i for i in range(MOD % 7)]
print(total(1000), shadow(), nested(10), declared(), bounded(), MOD, NEG)
''',
    'range_comprehensions_in_class_programs': '''class Grid:
    def __init__(self, n):
        self.rows = [[-1 for _ in range(4)] for _ in range(n)]
        self.down = [i * i for i in range(10, -10, -3)]
        self.empty = [i for i in range(5, 5)]
        self.wide = [i for i in range(-2**62, 2**62, 2**61)]
        self.neg = [i for i in range(0, -7, -2)]
grid = Grid(3)
print(grid.rows, grid.down, grid.empty, grid.wide, grid.neg)
''',
    'modular_powers': '''values = []
for base in (-7, 0, 3, 123456789):
    for exponent in (0, 1, 5, 10**9):
        for modulus in (1, 2, -13, 274010, 4294967291, -4294967291, 998244353):
            values.append(pow(base, exponent, modulus))
print(values)
print(pow(3, -1, 11), pow(-2, -3, 1000003), pow(5, -2, -97))
''',
    'wide_division_and_remainder': '''values = [0, 1, -1, 7, -7, 2**40 + 3, -(2**40) - 5, 2**62, -(2**62), 9223372036854775807, -9223372036854775807]
divisors = [1, -1, 3, -3, 1000000007, -998244353, 2**33 + 1]
class Grid:
    def __init__(self):
        self.rows = []
    def fill(self):
        for a in values:
            self.rows.append([(a // b, a % b, divmod(a, b)) for b in divisors])
        return self
grid = Grid().fill()
print(grid.rows[3], grid.rows[-1][-1])
print(pow(123456789, 10**6, 2**61 - 1), pow(-5, 3, 1000000007), pow(2**31 + 11, 2**20, 4294967311))
''',
    'join_mapped_text': '''class Bag:
    def __init__(self, items):
        self.items = items
    def text(self):
        return " ".join(map(str, self.items))
words = ["a", "bc", ""]
print(Bag([3, -1, 2**40]).text(), "|".join(map(str, range(5))), ",".join(map(str, words)), "-".join(map(str, "xyz")))
''',
    'deep_unwind_keeps_frames': '''import sys
sys.setrecursionlimit(5000)
class Node:
    def __init__(self, depth):
        self.depth = depth
def dive(node):
    if node.depth == 0:
        raise ValueError("bottom")
    return dive(Node(node.depth - 1))
try:
    dive(Node(2000))
except ValueError as error:
    print("caught", error)
print(dive(Node(3)))
''',
}


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeNumericPathTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_programs_match_cpython(self):
        for name, source in CASES.items():
            if name == 'wide_division_and_remainder':
                continue
            with self.subTest(name=name):
                self.exercise(source, '')

    def test_wide_division_matches_cpython(self):
        # Values beyond i64 need the i128 or bigint modes.
        import subprocess, sys, os, tempfile
        from pathlib import Path
        source = CASES['wide_division_and_remainder']
        expected = subprocess.run([sys.executable, '-I', '-c', source], text=True, capture_output=True, timeout=10)
        for mode in ('i128', 'bigint'):
            with self.subTest(mode=mode):
                result = transpile(source, TranspileOptions(arithmetic="python", integer=mode, filename='wide.py'))
                self.assertTrue(result.success, result.diagnostics)
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / 'wide.rs'
                    path.write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                           text=True, capture_output=True, timeout=120)
                    self.assertEqual(built.returncode, 0, built.stderr)
                    actual = subprocess.run([str(path.with_suffix(''))], text=True, capture_output=True, timeout=10,
                                            env={**os.environ, 'PATH': '/pytors-no-runtime-dependencies'})
                self.assertEqual(actual.stdout, expected.stdout)

    def test_settled_constant_is_a_literal_and_rebound_is_not(self):
        settled = transpile(CASES['settled_constant_in_methods'], TranspileOptions(arithmetic="python", integer='i64'))
        self.assertTrue(settled.success, settled.diagnostics)
        self.assertNotIn("name 'MOD' is not defined", settled.rust_source)
        for name in ('rebound_constant_stays_dynamic', 'constant_read_before_binding'):
            result = transpile(CASES[name], TranspileOptions(arithmetic="python", integer='i64'))
            self.assertTrue(result.success, result.diagnostics)
            self.assertIn("is not defined", result.rust_source)

    def test_namespace_writers_disable_constant_folding(self):
        source = 'MOD = 5\ndef f():\n    return MOD\nglobals()["MOD"] = 9\nprint(f())\n'
        result = transpile(source, TranspileOptions(arithmetic="python", integer='i64'))
        if result.success:
            self.assertIn("is not defined", result.rust_source)
        else:
            self.assertEqual(result.diagnostics[0].code, 'E006')

    def test_redundant_blocks_lose_only_outer_braces(self):
        self.assertEqual(strip_redundant_blocks('fn f()->i64{let a={{1+2}};a}'), 'fn f()->i64{let a={1+2};a}')
        self.assertEqual(strip_redundant_blocks('fn g(){if true{{h();}}else{{}}}'), 'fn g(){if true{h();}else{}}')
        kept = 'fn k(){let s=format!("{{}}",1);{let x=2;{x};}}'
        self.assertEqual(strip_redundant_blocks(kept), kept)


if __name__ == '__main__':
    unittest.main()
