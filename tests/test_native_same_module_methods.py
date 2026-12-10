"""Method calls inside the defining module keep the module view without re-reading it."""
import shutil
import tempfile
import unittest
from pathlib import Path

from py2fastrust import transpile, TranspileOptions
from tests import test_native_module_linking as _modules


PROJECT = {
    'forest.py': '''SCALE = 3
class Forest:
    def __init__(self, n):
        self.parent = [-1] * n
    def leader(self, a):
        if self.parent[a] < 0:
            return a
        self.parent[a] = self.leader(self.parent[a])
        return self.parent[a]
    def join(self, a, b):
        a = self.leader(a)
        b = self.leader(b)
        if a != b:
            self.parent[b] = a
        return a * SCALE
    def check(self, a):
        if a >= len(self.parent):
            raise IndexError("node " + str(a) + " outside " + str(SCALE))
        return self.leader(a)
def run(forest, pairs):
    return [forest.join(a, b) for a, b in pairs]
''',
    'main.py': '''from forest import Forest, run
SCALE = 100
class Local:
    def __init__(self, forest):
        self.forest = forest
    def apply(self, a, b):
        return self.forest.join(a, b) + SCALE
forest = Forest(12)
print(run(forest, [(0, 1), (2, 3), (1, 3), (5, 4)]))
print(Local(forest).apply(6, 7), forest.leader(3), SCALE)
forest.check(40)
''',
}


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeSameModuleMethodTests(unittest.TestCase):
    def test_cross_module_globals_and_errors_match_cpython(self):
        _modules.NativeLinkedModuleTests.exercise(self, PROJECT)

    def test_recursive_method_keeps_caller_module_view(self):
        with tempfile.TemporaryDirectory(prefix='pytors-same-module-') as directory:
            root = Path(directory)
            for name, source in PROJECT.items():
                (root / name).write_text(source)
            main = root / 'main.py'
            result = transpile(main.read_text(), TranspileOptions(filename=str(main), integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        source = result.rust_source
        # Forest.leader and Forest.join call Forest methods in their own
        # module: neither the recursive call nor the helper call reads the
        # receiver's class to switch modules.
        functions = source.split('\nfn ')
        for method in ('"leader")', '"join")'):
            bodies = [body for body in functions if method in body]
            self.assertTrue(bodies, method)
            for body in bodies:
                self.assertNotIn('.with_module_view(', body, method)
        # Calls from main into Forest methods still switch to forest's module.
        main_body = next(body for body in functions if body.startswith('class_function_0('))
        self.assertRegex(main_body, r'\.with_module_view\([^;\n]*\.class_definition\)*\.module\.clone\(\)\)')


if __name__ == '__main__':
    unittest.main()
