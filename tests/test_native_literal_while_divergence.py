"""An always-true while loop without a reached break never exits normally.

Returns from inside it must not add an implicit ``None`` result, so callers keep
the direct (scalar) lowering instead of the class-frame fallback.
"""
from pathlib import Path
from unittest import mock
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '4\n', 'def f(n):\n    left = [-1] * n\n    while True:\n        return left\np = f(int(input()))\nfor u, v in enumerate(p):\n    print(u, v)\n'),
    ('i128', '5\n', 'def f(n):\n    left = [0] * n\n    k = 0\n    while True:\n        k += 1\n        left[k % n] += k\n        if k > 7:\n            return left\nfor v in f(int(input())):\n    print(v)\n'),
    ('i64', '3\n', 'def f(n):\n    while 1:\n        if n > 10:\n            break\n        n += 4\n    return [n]\nfor v in f(int(input())):\n    print(v)\n'),
    ('i64', '3\n', 'def f(n):\n    total = []\n    while True:\n        total.append(n)\n        n -= 1\n        if n == 0:\n            return total\nprint(len(f(int(input()))))\n'),
    ('bigint', '2\n', 'def f(n):\n    while True:\n        return [n] * 3\nfor v in f(int(input())):\n    print(v * 10**30)\n'),
)


def run_rust(source, integer, stdin):
    result = transpile(source, TranspileOptions(license='none', integer=integer))
    directory = Path(tempfile.mkdtemp())
    try:
        if not result.success:
            return result, None
        (directory / 'main.rs').write_text(result.rust_source)
        built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                               capture_output=True, text=True, timeout=600)
        if built.returncode:
            raise AssertionError(built.stderr[-3000:])
        return result, subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
    finally:
        shutil.rmtree(directory)


class LiteralWhileDivergence(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_matches_cpython(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result, actual = run_rust(source, integer, stdin)
                self.assertTrue(result.success, result.diagnostics)
                self.assertEqual(actual.stdout, expected.stdout)

    def test_scalar_path_without_class_frames(self):
        import py2fastrust.native_classes as classes
        for integer in ('i64', 'i128'):
            with self.subTest(integer=integer), mock.patch.object(classes, 'try_generate_classes', return_value=None):
                result = transpile(CASES[0][2], TranspileOptions(license='none', integer=integer))
                self.assertTrue(result.success, result.diagnostics)


if __name__ == '__main__':
    unittest.main()
