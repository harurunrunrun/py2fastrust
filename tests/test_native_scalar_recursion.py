"""Recursive source functions run on the scalar path: results, list effects,
the recursion limit and the RecursionError traceback match CPython."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from py2fastrust import TranspileOptions, transpile


SOURCES = {'raised_limit': 'import sys\nsys.setrecursionlimit(3000)\ndef f(n):\n    if n == 0:\n        return 0\n    return f(n - 1) + 1\nprint(f(2500))\ndef down(n):\n    return down(n + 1)\ndown(0)\n', 'deep': 'def depth(n):\n    if n == 0:\n        return 0\n    return depth(n - 1) + 1\nprint(depth(900))\ndef down(n):\n    return down(n + 1)\ndown(0)\n', 'mutual': 'def even(n):\n    if n == 0:\n        return True\n    return odd(n - 1)\ndef odd(n):\n    if n == 0:\n        return False\n    return even(n - 1)\nprint(even(10), odd(7), even(995))\n', 'lists': 'def build(values, lo, hi, out):\n    if hi - lo == 1:\n        out.append(values[lo])\n        return values[lo]\n    mid = (lo + hi) // 2\n    a = build(values, lo, mid, out)\n    b = build(values, mid, hi, out)\n    out.append(a + b)\n    return a + b\ndef fft(f):\n    n = len(f)\n    if n == 1:\n        return\n    u = f[0::2]\n    v = f[1::2]\n    fft(u)\n    fft(v)\n    for i in range(n // 2):\n        f[i] = u[i] + v[i]\n        f[i + n // 2] = u[i] - v[i]\nout = []\nprint(build([3, 1, 4, 1, 5, 9, 2, 6], 0, 8, out), out)\ng = list(range(8))\nfft(g)\nprint(g)\n', 'wrapped': 'def main():\n    n = int(input())\n    def_total = 0\n    print(solve(n))\ndef solve(n):\n    if n <= 1:\n        return n\n    return solve(n - 1) + solve(n - 2)\nmain()\n', 'boundary_996': 'def f(n):\n    if n == 0:\n        return 0\n    return f(n - 1) + 1\nprint(f(996))\n', 'boundary_997': 'def f(n):\n    if n == 0:\n        return 0\n    return f(n - 1) + 1\nprint(f(997))\n', 'boundary_998': 'def f(n):\n    if n == 0:\n        return 0\n    return f(n - 1) + 1\nprint(f(998))\n', 'boundary_999': 'def f(n):\n    if n == 0:\n        return 0\n    return f(n - 1) + 1\nprint(f(999))\n', 'main_boundary': 'def g(n):\n    if n == 0:\n        return 0\n    return g(n - 1) + 1\ndef main():\n    print(g(996))\n    print(g(997))\nmain()\n'}


def _cpython_traceback(text):
    """CPython's traceback without its source excerpts and caret lines."""
    lines = [line for line in text.splitlines() if not line.startswith('    ')]
    return '\n'.join(re.sub(r'File ".*?([^/"]+)"', r'File "\1"', line) for line in lines)


class ScalarRecursionSelection(unittest.TestCase):
    def test_recursive_programs_use_the_scalar_path(self):
        for name, source in SOURCES.items():
            for integer in ('i64', 'i128'):
                with self.subTest(name=name, integer=integer):
                    result = transpile(source, TranspileOptions(integer=integer, license='none', arithmetic='python'))
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertNotIn('ClassScope', result.rust_source)
                    self.assertIn('native_depth_check', result.rust_source)


class DeepLimitSelection(unittest.TestCase):
    def test_limits_beyond_the_native_stack_share_keep_frames(self):
        source = 'import sys\nsys.setrecursionlimit(10 ** 6)\ndef f(n):\n    return 0 if n == 0 else f(n - 1) + 1\nprint(f(10))\n'
        result = transpile(source, TranspileOptions(integer='i64', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('native_depth_check', result.rust_source)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ScalarRecursionExecution(unittest.TestCase):
    def test_programs_match_cpython(self):
        with tempfile.TemporaryDirectory(prefix='pytors-recursion-') as directory:
            for name, source in SOURCES.items():
                script = Path(directory) / (name + '.py')
                script.write_text(source)
                expected = subprocess.run([sys.executable, '-I', '-S', str(script)], input='12\n', text=True,
                                          capture_output=True, timeout=60)
                for integer in ('i64', 'i128', 'bigint'):
                    with self.subTest(name=name, integer=integer):
                        result = transpile(source, TranspileOptions(integer=integer, arithmetic='python',
                                                                    filename=name + '.py'))
                        self.assertTrue(result.success, result.diagnostics)
                        path = Path(directory) / (name + integer + '.rs')
                        path.write_text(result.rust_source)
                        binary = path.with_suffix('')
                        build = subprocess.run(['rustc', '-O', '--edition=2021', str(path), '-o', str(binary)],
                                               capture_output=True, text=True, timeout=300)
                        self.assertEqual(build.returncode, 0, build.stderr)
                        actual = subprocess.run([str(binary)], input='12\n', text=True, capture_output=True,
                                                timeout=60, env={**os.environ, 'PATH': '/no-python-runtime'})
                        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout))
                        self.assertEqual(actual.stderr.strip(), _cpython_traceback(expected.stderr).strip())


if __name__ == '__main__':
    unittest.main()
