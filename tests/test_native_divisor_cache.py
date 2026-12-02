"""Division by runtime divisors keeps exact results while reusing reciprocals."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


# Alternating divisors exercise cache hits, swaps and evictions; dividends cover
# zero, exact multiples, values just below multiples and the 64-bit boundary.
SOURCE = '''divisors = list(map(int, input().split()))
values = list(map(int, input().split()))
total = 0
rows = []
for round in range(3):
    for d in divisors:
        for v in values:
            q, r = divmod(v, d)
            rows.append((v // d, v % d, q, r))
            total = (total * 31 + v % d % 1000000007 + v // d % 1000000007) % 1000000007
print(total)
print(rows[:40])
print(rows[-40:])
'''


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class DivisorCacheTests(unittest.TestCase):
    def test_alternating_runtime_divisors_match_cpython(self):
        cases = {
            'i64': ('1 2 3 7 998244353 167772161 469762049 1000000007 9223372036854775807 -3 -998244353',
                    '0 1 5 6 7 998244352 998244353 998244354 4611686018427387903 9223372036854775807 -1 -7 -998244353'),
            # Divisors from 2**64 up must not be truncated to 64 bits.
            'i128': ('1 3 998244353 1224736769 18446744073709551615 18446744073709551616 18446744073709551619 9223372036854775807 -5',
                     '0 2 18446744073709551615 18446744073709551616 340282366920938463463374607431768211 -18446744073709551615 9223372036854775808'),
        }
        with tempfile.TemporaryDirectory(prefix='pytors-divisor-cache-') as directory:
            for integer, (divisors, values) in cases.items():
                data = divisors + '\n' + values + '\n'
                expected = subprocess.run([sys.executable, '-c', SOURCE], input=data, capture_output=True, text=True, timeout=30)
                result = transpile(SOURCE, TranspileOptions(integer=integer, arithmetic='python', license='none'))
                self.assertTrue(result.success, result.diagnostics)
                path = Path(directory) / f'{integer}.rs'
                path.write_text(result.rust_source)
                built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                       capture_output=True, text=True, timeout=300)
                self.assertEqual(built.returncode, 0, built.stderr)
                actual = subprocess.run([str(path.with_suffix(''))], input=data, capture_output=True, text=True, timeout=30)
                with self.subTest(integer=integer):
                    self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)


if __name__ == '__main__':
    unittest.main()
