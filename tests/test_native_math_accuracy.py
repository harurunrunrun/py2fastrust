"""Differential tests for compensated sums and adjacent float steps."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

CASES = (
    ('i64', '', '''
from math import fsum
print(fsum([0.1, 0.3, 0.2, 0.4, 0.1]))
print(fsum([1e100, 1., -1e100]))
print(fsum([1e-16, 1., 1e16]))
print(fsum([3, True, -2, 0.5]), fsum([]), fsum([-0.0]))
print(fsum(float(i) / 7. for i in range(20)))
print(fsum([float('inf'), 2.]))
print(fsum([float('nan'), 3.]))
try:
    fsum([float('inf'), float('nan'), float('-inf')])
except ValueError as error:
    print(str(error))
try:
    fsum([1e308, 1e308, -1e308])
except OverflowError as error:
    print(str(error))
try:
    fsum([1., 'str'])
except TypeError as error:
    print(str(error))
try:
    fsum(seq=[])
except TypeError as error:
    print(str(error))
'''),
    ('i64', '2\n', '''
import math
from math import nextafter as nearby
steps = int(input())
tiny = 5e-324
print(math.nextafter(1.0, 0.0))
print(nearby(-tiny, 0.0), nearby(-tiny, 0.0, steps=None), nearby(-tiny, 0.0, steps=1))
print(nearby(tiny, -0.0), nearby(tiny, -0.0, steps=True))
print(nearby(-tiny, tiny, steps=steps), nearby(-tiny, tiny, steps=0))
print(nearby(-0.0, 0.0), nearby(-0.0, 0.0, steps=0))
print(nearby(float('inf'), 0.), nearby(float('-inf'), 0.))
print(nearby(float('nan'), 1.), nearby(1., float('nan')))
try:
    nearby(1., 2., steps=-steps)
except ValueError as error:
    print(str(error))
try:
    nearby(1., 2., steps=2.)
except TypeError as error:
    print(str(error))
try:
    nearby(1., 0., 2)
except TypeError as error:
    print(str(error))
try:
    nearby(1., 0., count=1)
except TypeError as error:
    print(str(error))
'''),
    ('i128', '', '''
from math import fsum, nextafter
print(nextafter(-1, 1, steps=1 << 100))
print(fsum([1 << 100, -(1 << 100), 3]))
'''),
    ('bigint', '', '''
from math import fsum, nextafter
steps = 1 << 3000
print(nextafter(-1, 1, steps=steps))
print(nextafter(False, True, steps=True))
choice = None if len(str(steps)) > 5 else 0
print(nextafter(-5e-324, 0., steps=choice))
try:
    fsum([steps])
except OverflowError as error:
    print(str(error))
try:
    nextafter(steps, 0, steps=-1)
except OverflowError as error:
    print(str(error))
'''),
)


@unittest.skipUnless(shutil.which('rustc') and shutil.which('python3.14'), 'Rust and CPython 3.14 are required')
class MathAccuracyTests(unittest.TestCase):
    def test_compiled_outputs(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index, integer=integer):
                expected = subprocess.run(['python3.14', '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                self.assertEqual(expected.returncode, 0, expected.stderr)
                result = transpile(source, TranspileOptions(license='none', integer=integer))
                self.assertTrue(result.success, result.diagnostics)
                with tempfile.TemporaryDirectory() as tmp:
                    folder = Path(tmp)
                    (folder / 'main.rs').write_text(result.rust_source)
                    compiled = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=folder,
                                              capture_output=True, text=True, timeout=600)
                    self.assertEqual(compiled.returncode, 0, compiled.stderr)
                    actual = subprocess.run([str(folder / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                self.assertEqual(actual.returncode, 0, actual.stderr)
                self.assertEqual(actual.stdout, expected.stdout)
                self.assertEqual(actual.stderr, expected.stderr)


if __name__ == '__main__':
    unittest.main()
