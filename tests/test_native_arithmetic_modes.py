"""Integer // % divmod follow the selected rust (truncating) or python (floor) semantics."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from py2fastrust import transpile, TranspileOptions


PROGRAM = '''LIMIT = 998244353
xs = [7, -7, 13, -13, 0, 2**40 + 3, -(2**40) - 5, 9223372036854775807]
ys = [3, -3, 1000000007, -5, 1]
rows = []
for x in xs:
    for y in ys:
        rows.append((x // y, x % y, divmod(x, y)))
print(rows)
print(-7 // 2, -7 % 2, 7 // -2, 7 % -2)
def mixed(a, b):
    a //= 2
    return a // b, a % b, (a * 31) % LIMIT, (a - 1000) // 7
print([mixed(a, b) for a in (-100, 100, -1) for b in (3, -3)])
class Cell:
    def __init__(self, value):
        self.value = value
    def parts(self):
        return self.value // 4, self.value % 4, self.value % LIMIT
print([Cell(v).parts() for v in (-9, 9)])
'''


def truncating(source):
    """CPython reference for Rust semantics: the same program with truncating helpers."""
    import ast

    class Rewrite(ast.NodeTransformer):
        def visit_BinOp(self, node):
            self.generic_visit(node)
            if isinstance(node.op, (ast.FloorDiv, ast.Mod)):
                name = '_tdiv' if isinstance(node.op, ast.FloorDiv) else '_tmod'
                return ast.Call(ast.Name(name, ast.Load()), [node.left, node.right], [])
            return node

        def visit_AugAssign(self, node):
            self.generic_visit(node)
            if isinstance(node.op, (ast.FloorDiv, ast.Mod)):
                name = '_tdiv' if isinstance(node.op, ast.FloorDiv) else '_tmod'
                load = ast.Name(node.target.id, ast.Load())
                return ast.Assign([node.target], ast.Call(ast.Name(name, ast.Load()), [load, node.value], []))
            return node

        def visit_Call(self, node):
            self.generic_visit(node)
            if isinstance(node.func, ast.Name) and node.func.id == 'divmod':
                node.func = ast.Name('_tdivmod', ast.Load())
            return node

    tree = ast.fix_missing_locations(Rewrite().visit(ast.parse(source)))
    prelude = ('def _tdiv(a, b):\n q = abs(a) // abs(b)\n return -q if (a < 0) != (b < 0) else q\n'
               'def _tmod(a, b):\n return a - b * _tdiv(a, b)\n'
               'def _tdivmod(a, b):\n return (_tdiv(a, b), _tmod(a, b))\n')
    return prelude + ast.unparse(tree) + '\n'


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeArithmeticModeTests(unittest.TestCase):
    def run_program(self, source, **options):
        result = transpile(source, TranspileOptions(license='none', **options))
        self.assertTrue(result.success, result.diagnostics)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            self.assertNotIn('warning', built.stderr)
            actual = subprocess.run([str(path.with_suffix(''))], capture_output=True, text=True, timeout=30,
                                    env={**os.environ, 'PATH': '/pytors-no-runtime-dependencies'})
        return result.rust_source, actual.stdout

    def cpython(self, source):
        return subprocess.run([sys.executable, '-I', '-c', source], capture_output=True, text=True, timeout=30).stdout

    def test_python_mode_matches_cpython(self):
        expected = self.cpython(PROGRAM)
        for integer in ('i64', 'i128', 'bigint'):
            with self.subTest(integer=integer):
                text, output = self.run_program(PROGRAM, integer=integer, arithmetic='python')
                self.assertEqual(output, expected)
                self.assertIn('// Arithmetic: python.', text)

    def test_rust_mode_truncates_and_is_default(self):
        expected = self.cpython(truncating(PROGRAM))
        self.assertNotEqual(expected, self.cpython(PROGRAM))
        for integer in ('i64', 'i128'):
            with self.subTest(integer=integer):
                text, output = self.run_program(PROGRAM, integer=integer)
                self.assertEqual(output, expected)
                self.assertIn('// Arithmetic: rust.', text)

    def test_bigint_keeps_python_semantics(self):
        text, output = self.run_program(PROGRAM, integer='bigint', arithmetic='rust')
        self.assertEqual(output, self.cpython(PROGRAM))
        self.assertIn('// Arithmetic: python.', text)

    def test_source_directive_and_validation(self):
        source = '# pytors: --arith python\n' + PROGRAM
        _, output = self.run_program(source, integer='i64')
        self.assertEqual(output, self.cpython(PROGRAM))
        rejected = transpile('print(1)\n', TranspileOptions(arithmetic='c'))
        self.assertFalse(rejected.success)
        self.assertEqual(rejected.diagnostics[0].code, 'E004')


if __name__ == '__main__':
    unittest.main()
