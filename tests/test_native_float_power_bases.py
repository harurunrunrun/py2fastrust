"""Float powers of provably non-negative bases are real and stay native."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


REAL = '''T_START = 45.0
T_END = 1.0
SCALE = 3
span = float(input())
total = 0.0
for step in range(5):
    progress = step / span
    total += T_START * (T_END / T_START) ** progress + (SCALE * T_END + 2) ** (progress / 2)
print(total, (T_END / T_START) ** 0.25)
'''

REBOUND = '''BASE = 2.0
def change():
    global BASE
    BASE = -2.0
change()
print(BASE ** float(input()))
'''


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class FloatPowerBases(unittest.TestCase):
    def run_program(self, source, data):
        result = transpile(source, TranspileOptions(arithmetic='python', license='none'))
        expected = subprocess.run([sys.executable, '-c', source], input=data, capture_output=True, text=True, timeout=30)
        if not result.success:
            return None, expected, result
        with tempfile.TemporaryDirectory(prefix='pytors-float-power-') as directory:
            path = Path(directory) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            actual = subprocess.run([str(path.with_suffix(''))], input=data, capture_output=True, text=True, timeout=30)
        return actual, expected, result

    def test_module_constant_bases_are_real_and_scalar(self):
        actual, expected, result = self.run_program(REAL, '4\n')
        self.assertIsNotNone(actual, result.diagnostics)
        self.assertNotIn('ClassScope', result.rust_source)
        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout))

    def test_rebound_or_negative_bases_keep_complex_results(self):
        for source in (REBOUND, 'NEG = -2.0\nprint(NEG ** float(input()))\n', 'B = 2.0\nB = -B\nprint(B ** float(input()))\n'):
            with self.subTest(source=source):
                actual, expected, result = self.run_program(source, '0.5\n')
                if actual is not None:
                    self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout))
                else:
                    self.assertEqual(result.diagnostics[0].code, 'E006')

    def test_integer_bases_that_wrap_negative_keep_complex_results(self):
        # i64 wraps these bases to negative values, whose powers are complex.
        wrapped = lambda value: (value + (1 << 63)) % (1 << 64) - (1 << 63)
        for source, base in (('BIG = 3037000500\nprint((BIG * BIG) ** float(input()))\n', 3037000500 * 3037000500),
                             ('print(9223372036854775808 ** float(input()))\n', 1 << 63)):
            with self.subTest(source=source):
                actual, _, result = self.run_program(source, '0.5\n')
                reference = subprocess.run([sys.executable, '-c', f'print(({wrapped(base)}) ** 0.5)'],
                                           capture_output=True, text=True, timeout=30)
                if actual is not None:
                    self.assertEqual((actual.returncode, actual.stdout), (reference.returncode, reference.stdout))
                else:
                    self.assertEqual(result.diagnostics[0].code, 'E006')


if __name__ == '__main__':
    unittest.main()
