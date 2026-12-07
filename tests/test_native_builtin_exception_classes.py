"""Builtin arithmetic/runtime exception classes can be raised and caught; sys stream imports link."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''def check(n):
    if n > 3:
        raise OverflowError("too big", n)
    if n < 0:
        raise ZeroDivisionError
    return n
for v in [1, 5, -1]:
    try:
        print(check(v))
    except ArithmeticError as exc:
        print(str(exc))
try:
    raise NotImplementedError("later")
except RuntimeError as exc:
    print('runtime', exc)
try:
    1 // 0
except ArithmeticError as exc:
    print('builtin', exc)
try:
    raise AssertionError()
except Exception as exc:
    print(repr(str(exc)))
try:
    raise RecursionError("deep")
except RecursionError as exc:
    print(exc)
'''


class BuiltinExceptionClasses(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64',):
            with self.subTest(integer=integer):self.check(integer)

    def test_sys_stream_imports(self):
        global PROGRAM
        saved = PROGRAM
        PROGRAM = 'from sys import stdin, stdout\nstdout.write(stdin.readline())\nprint(9)\n'
        try:
            self.check('i64')
        finally:
            PROGRAM = saved

    def check(self, integer):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input='40\n', capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input='40\n', capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
