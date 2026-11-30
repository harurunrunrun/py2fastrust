"""Calls into short acyclic call chains skip the logical recursion counter."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


# A recursive walker whose helpers never recurse, with tracebacks from a helper.
RECURSIVE_WITH_LEAVES = '''import sys
sys.setrecursionlimit(10 ** 5)
log = []
def scale(x, k):
    if x < 0:
        raise ValueError("negative " + str(x))
    return x * k % 1000003
def mix(a, b):
    return scale(a, 3) + scale(b, 5)
def walk(n, acc):
    if n == 0:
        return acc
    log.append(mix(n, acc) % 7)
    return walk(n - 1, mix(acc, n) % 1000003)
print(walk(3000, 1), sum(log), len(log))
try:
    walk(2, -10)
except ValueError as error:
    print("ValueError", error)
'''

# Lowering the limit keeps an exact guard on every call, including helpers.
LOWERED_LIMIT = '''import sys
def leaf():
    print("leaf ran")
    return 1
def middle():
    return leaf() + 1
def down(n):
    if n == 0:
        return middle()
    return down(n - 1)
sys.setrecursionlimit(30)
try:
    print(down(26))
except RecursionError:
    print("RecursionError")
print(down(5))
'''

# A recursive module function in the frame-based ABI calls itself without
# reloading its own global binding or switching module views.
SELF_RECURSIVE_ARRAY = '''import sys
from array import array
sys.setrecursionlimit(10 ** 5)
data = array('i', [0])
def down(n, acc):
    if n == 0:
        return acc
    data.append(n % 7)
    return down(n - 1, (acc * 3 + data[-1]) % 1000003)
def stop(n):
    if n == 0:
        return data[10 ** 6]
    return stop(n - 1)
print(down(5000, 1), len(data), sum(data))
try:
    stop(3)
except IndexError as error:
    print("IndexError", error)
'''

DIRECT_CALL = r'\(class_function_\d+\(&class_scope,[^()]*\)\)\.map_err'


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeDepthFreeCallTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_programs_match_cpython(self):
        for source in (RECURSIVE_WITH_LEAVES, LOWERED_LIMIT, SELF_RECURSIVE_ARRAY):
            with self.subTest(source=source.splitlines()[1]):
                self.exercise(source)

    def test_leaf_calls_have_no_counter(self):
        result = transpile(RECURSIVE_WITH_LEAVES, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        # mix -> scale and walk -> mix call directly (keeping the traceback frame),
        # and the short helpers are offered to Rust for inlining.
        self.assertRegex(result.rust_source, DIRECT_CALL)
        self.assertNotRegex(result.rust_source, r'class_sync_call\(&class_scope,\|\|class_function_[12]\(')
        self.assertRegex(result.rust_source, r'#\[inline\(always\)\]\nfn class_function_[12]\(')

    def test_lowered_limit_keeps_guards(self):
        result = transpile(LOWERED_LIMIT, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotRegex(result.rust_source, DIRECT_CALL)

    def test_self_recursion_skips_global_reload(self):
        result = transpile(SELF_RECURSIVE_ARRAY, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('with_module_view', result.rust_source)
        self.assertRegex(result.rust_source, r'class_sync_call\(&class_scope,\|\|class_function_\d+\(&class_scope,')


if __name__ == '__main__':
    unittest.main()
