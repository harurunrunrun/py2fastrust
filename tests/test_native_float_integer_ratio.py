"""float.is_integer/as_integer_ratio and the int counterparts match CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''print((2.0).is_integer(), (0.5).as_integer_ratio())
n = int(input())
xs = [i / 8 - 1.25 for i in range(n)] + [0.0, -0.0, 1e300, 5e-324, -3.75, 0.1, float('inf'), float('nan')]
for x in xs:
    print(x.is_integer(), end=' ')
print()
for x in xs[:n + 4]:
    print(x.as_integer_ratio(), end=' ')
print()
print((7).is_integer(), (-7).as_integer_ratio(), (0.1).as_integer_ratio())
for bad in xs[-2:]:
    try:
        print(bad.as_integer_ratio())
    except OverflowError as e:
        print('OverflowError', e)
    except ValueError as e:
        print('ValueError', e)
'''


class FloatIntegerRatio(unittest.TestCase):
    def test_modes(self):
        for integer in ('bigint',):
            with self.subTest(integer=integer):self.check(integer)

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
