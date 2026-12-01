"""Classes inside natively adapted stdlib modules do not force the linked frame ABI."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


BFS = '''from collections import deque
n = 7
g = [[] for _ in range(n)]
for a, b in ((0, 1), (1, 2), (2, 3), (0, 4), (4, 5)):
    g[a].append(b)
    g[b].append(a)
dist = [-1] * n
dist[0] = 0
q = deque([0])
while q:
    v = q.popleft()
    for to in g[v]:
        if dist[to] < 0:
            dist[to] = dist[v] + 1
            q.append(to)
print(dist, len(q))
'''

# The main program's own class plus a type() read still need the class ABI.
OWN_TYPE = '''from collections import deque
class Point:
    pass
q = deque([Point()])
print(type(q.popleft()) is Point, type(3).__name__)
'''

# Programs the scalar backend cannot lower still use the linked backend.
LOOP_IMPORT = '''for round in range(2):
    from collections import deque
    q = deque([round, round + 1])
    q.rotate(1)
    print(list(q))
'''


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeAdapterTypeLinkingTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_programs_match_cpython(self):
        for source in (BFS, OWN_TYPE, LOOP_IMPORT):
            with self.subTest(source=source.splitlines()[1]):
                self.exercise(source)

    def test_deque_import_keeps_the_scalar_path(self):
        result = transpile(BFS, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('ClassScope', result.rust_source)

    def test_own_classes_with_type_reads_stay_linked(self):
        result = transpile(OWN_TYPE, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertIn('ClassScope', result.rust_source)

    def test_scalar_rejections_retry_the_linked_backend(self):
        result = transpile(LOOP_IMPORT, TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertIn('ClassScope', result.rust_source)


if __name__ == '__main__':
    unittest.main()
