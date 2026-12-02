"""Constants beyond the fixed width make exactly the values that need it
exact Python integers; everything else keeps native integers."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from py2fastrust import TranspileOptions, transpile
from wrapping_reference import execute


EXACT = {'beyond_width_literals': 'print((18446744073709551617+1)*3)\nprint((170141183460469231731687303715884105727+1)*3)\n', 'a': 'N = 100\nMASK = (1 << N) - 1\nclass Box:\n    def __init__(self):\n        self.taken = 0\n    def add(self, i):\n        self.taken |= 1 << i\n        return self.taken & MASK\nb = Box()\nfor i in (3, 70, 99, 120):\n    print(b.add(i))\nx = b.taken\nprint(x >> 60, x - 1, (x & -x), x > MASK)\n', 'b': 'MASK = (1 << 80) - 1\nx = 0\nfor i in range(0, 90, 7):\n    x |= 1 << i\nlow = x & -x\nprint(x & MASK, x >> 50, low.bit_length() if low else 0, ~x & MASK)\nmasks = [0] * 4\nfor i in range(100):\n    masks[i % 4] |= 1 << i\nprint(masks[3] > masks[1], masks[2] ^ masks[0])\n', 'c': 'N = 70\nMASK = (1 << N) - 1\nclass S:\n    def __init__(self):\n        self.cache = {}\n        self.mask_x = [0] * 10\n        for i in range(10):\n            self.mask_x[i] = (1 << (i * 13)) | (self.mask_x[i - 1] if i else 0)\n    def edge(self, a, b):\n        key = a * 100 + b\n        cached = self.cache.get(key)\n        if cached is not None:\n            return cached\n        result = []\n        for t in (1, 2):\n            m = self.mask_x[min(9, b + t)] ^ self.mask_x[max(0, a - t)]\n            result.append((m & MASK, m >> N))\n        self.cache[key] = result\n        return result\ns = S()\nprint(s.edge(1, 5), s.edge(1, 5)[0][1], s.edge(2, 8))\n', 'inf': 'INF = 10 ** 20\nn = 5\nd = [INF] * n\nd[0] = 0\nfor i in range(1, n):\n    d[i] = min(d[i], d[i - 1] + i)\nprint(d, INF)\n', 'lit': 'BIG = 123456789012345678901234567890\nNEG = -(10 ** 25) + 7\nprint(BIG, NEG, BIG + NEG, BIG > 5, 5 < NEG)\n'}

FITTING = 'N = 20\nFULL = (1 << N) - 1\ndp = [0] * (1 << N)\nfor mask in range(1, 1 << 10):\n    low = mask & -mask\n    dp[mask] = dp[mask ^ low] + low.bit_length()\nprint(sum(dp), FULL)\n'

# A mask whose uses are truth tests and exact integer methods stays exact.
EXACT['truth_and_methods'] = ('N = 90\nMASK = (1 << N) - 1\ntaken = (1 << 70) | 5\neligible = MASK & ~taken\n'
                              'order = []\nwhile eligible and len(order) < 6:\n    low = eligible & -eligible\n'
                              '    order.append(low.bit_length() - 1)\n    eligible ^= low\n'
                              'if not eligible:\n    print("empty")\nprint(order, eligible.bit_count(), eligible > 0 if eligible else -1)\n')

SENTINEL = ('INF = 10 ** 30\nvalues = [5, -3, 8, 1]\nbest = [INF] * 3\nfor i in range(3):\n'
            '    low = INF\n    for v in values[i:]:\n        if v + i < low:\n            low = v + i\n'
            '    best[i] = min(best[i], low)\nprint(*best, INF, max(best) < INF, min(INF, 7))\n')

FALLBACK = 'KEY = 1 << 80\nseen = {KEY: 1}\nprint(len(seen))\n'


class WideIntegerSelection(unittest.TestCase):
    def test_programs_with_wide_constants_use_exact_values(self):
        for name, source in EXACT.items():
            with self.subTest(name=name):
                result = transpile(source, TranspileOptions(integer='i64', license='none', arithmetic='python'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('WideInt', result.rust_source)

    def test_fitting_shifts_keep_native_integers_and_the_scalar_path(self):
        result = transpile(FITTING, TranspileOptions(integer='i64', license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('WideInt', result.rust_source)
        self.assertNotIn('ClassScope', result.rust_source)

    def test_i64_sentinels_beyond_the_width_use_native_128_bit_integers(self):
        result = transpile(SENTINEL, TranspileOptions(integer='i64', license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('WideInt', result.rust_source)
        self.assertNotIn('ClassScope', result.rust_source)
        self.assertIn('i128', result.rust_source)
        # Arithmetic on the large value, or a variable shift, keeps exact wide values.
        for source in ('INF = 10 ** 30\nprint(min(INF, 5), INF + 1)\n', 'INF = 10 ** 30\nk = int(\'3\')\nprint(min(INF, 5), 1 << k)\n'):
            result = transpile(source, TranspileOptions(integer='i64', license='none', arithmetic='python'))
            self.assertTrue(result.success, result.diagnostics)
            self.assertIn('WideInt', result.rust_source)

    def test_unsupported_wide_operations_keep_mode_wrapping(self):
        result = transpile(FALLBACK, TranspileOptions(integer='i64', license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('WideInt', result.rust_source)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class WideIntegerExecution(unittest.TestCase):
    def run_program(self, source, integer, directory, name):
        result = transpile(source, TranspileOptions(integer=integer, license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        path = Path(directory) / (name + integer + '.rs')
        path.write_text(result.rust_source)
        binary = path.with_suffix('')
        build = subprocess.run(['rustc', '-O', '--edition=2021', str(path), '-o', str(binary)],
                               capture_output=True, text=True, timeout=300)
        self.assertEqual(build.returncode, 0, build.stderr)
        return subprocess.run([str(binary)], capture_output=True, text=True, timeout=60), result.rust_source

    def test_exact_programs_match_cpython(self):
        with tempfile.TemporaryDirectory(prefix='pytors-wide-') as directory:
            for name, source in {**EXACT, 'fitting': FITTING, 'sentinel': SENTINEL}.items():
                expected = subprocess.run([sys.executable, '-I', '-S', '-c', source], capture_output=True, text=True, timeout=60)
                for integer in ('i64', 'i128'):
                    with self.subTest(name=name, integer=integer):
                        actual, _ = self.run_program(source, integer, directory, name)
                        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout))

    def test_fallback_matches_the_wrapping_reference(self):
        with tempfile.TemporaryDirectory(prefix='pytors-wide-') as directory:
            actual, rust = self.run_program(FALLBACK, 'i64', directory, 'fallback')
            expected = execute(FALLBACK, 'i64', exact='WideInt' in rust)
            self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
