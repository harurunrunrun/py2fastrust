"""Module constants and functions bound before any user code, including linked programs."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


CASES = {
    # array is linked, so module globals have module-qualified binding names.
    'linked_setup_then_constants': '''import sys
from array import array
MOD = 998244353
sys.setrecursionlimit(10 ** 4)
reader = sys.stdin.readline
values = array('I', [0])
shape = list(map(int, "3 4".split()))
def grow(x):
    values.append(x % MOD)
    return len(values) - 1
def walk(k, depth):
    if depth == 0:
        return values[k]
    return (walk(grow(values[k] * 31 + depth), depth - 1) + MOD - 5) % MOD
print(walk(0, 40), len(values), shape, MOD)
''',
    'rebound_function_stays_dynamic': '''from array import array
def pick(x):
    return x + 1
def other(x):
    return x * 10
def run(x):
    return pick(x)
data = array('i', [1, 2])
print(run(4))
pick = other
print(run(4), data[1])
''',
    'setup_call_runs_user_code': '''def early(x):
    return later(x) + 1
def later(x):
    return x * 2
FIRST = early(3)
def later(x):
    return x * 3
def use():
    return early(1) + FIRST
print(use())
''',
    'shadowed_builtin_in_setup': '''def len(value):
    print("user len", value)
    return 7
SIZE = len([1, 2])
LIMIT = 50
def scaled(x):
    return x * LIMIT % 13 + SIZE
print(scaled(9))
''',
}


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeSettledModuleBindingTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_programs_match_cpython(self):
        for name, source in CASES.items():
            with self.subTest(name=name):
                self.exercise(source, '')

    def test_linked_constants_and_functions_are_settled(self):
        result = transpile(CASES['linked_setup_then_constants'], TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn("name 'MOD' is not defined", result.rust_source)
        # Calls to settled functions need no payload lookup of their module.
        self.assertNotIn('class_global_payload_', result.rust_source)

    def test_rebound_and_late_bindings_stay_checked(self):
        rebound = transpile(CASES['rebound_function_stays_dynamic'], TranspileOptions(integer='i64'))
        self.assertTrue(rebound.success, rebound.diagnostics)
        self.assertIn("name 'pick' is not defined", rebound.rust_source)


if __name__ == '__main__':
    unittest.main()
