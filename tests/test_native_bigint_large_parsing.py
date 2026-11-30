"""Large decimal int() parsing (divide-and-conquer chunk combination), compared with CPython."""
import unittest

from py2fastrust import TranspileOptions, transpile


class NativeBigintLargeParsingTests(unittest.TestCase):
    def test_large_decimal_strings_round_trip(self):
        source = '''import sys
sys.set_int_max_str_digits(0)
pieces = []
for size in [1, 9, 18, 287, 288, 289, 577, 4000, 9001]:
    text = "".join(str((i * 7 + size) % 10) for i in range(size))
    pieces.append(text)
pieces.append("0" * 700 + "1" + "0" * 1200)
pieces.append("-" + "9" * 3000)
pieces.append("+" + "1_234" * 400)
pieces.append("0" * 2000)
total = 0
for text in pieces:
    value = int(text)
    total += value % 1000000007
    back = str(value)
    print(len(back), back[:12], back[-12:], value.bit_length(), value % 998244353)
print(total)
big = int("7" * 5000)
q, r = divmod(big, int("3" * 2400))
print(str(q)[:20], r % 1000000007, int(str(big)) == big)
for bad in ["1" * 900 + "x", "_" + "1" * 900, "1" * 900 + "_"]:
    try:
        int(bad)
    except ValueError:
        print("ValueError", len(bad))
'''
        # Only the unbounded mode parses arbitrarily large decimals exactly.
        compare_modes_bigint(self, source)


def compare_modes_bigint(test, source):
    import os, subprocess, sys, tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory(prefix='pytors-big-parse-') as directory:
        script = Path(directory) / 'program.py'
        script.write_text(source)
        expected = subprocess.run([sys.executable, '-I', '-S', str(script)], capture_output=True, text=True, timeout=60)
        result = transpile(source, TranspileOptions(integer='bigint', filename=str(script), license='none'))
        test.assertTrue(result.success, result.diagnostics)
        rust = Path(directory) / 'big.rs'
        rust.write_text(result.rust_source)
        for optimized in (False, True):
            binary = rust.with_suffix('.opt' if optimized else '.debug')
            built = subprocess.run(['rustc', '--edition=2021', *(['-O'] if optimized else []), str(rust), '-o', str(binary)],
                                   capture_output=True, text=True, timeout=300)
            test.assertEqual(built.returncode, 0, built.stderr)
            test.assertNotIn('warning', built.stderr)
            actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120,
                                    env={**os.environ, 'PATH': '/no-python-runtime'})
            with test.subTest(optimized=optimized):
                test.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)


if __name__ == '__main__':
    unittest.main()
