"""Constant divisors preserve floor arithmetic and checked operand evaluation."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from py2fastrust import transpile, TranspileOptions
from tests import test_native_lexical_closures as lexical
from wrapping_reference import execute
from native_boundaries import build_levels


def source(divisor):
    return ('def factory():\n'
            f' divisor={divisor!r}\n'
            ' def calculate(value):return value%divisor,value//divisor\n'
            ' return calculate\n'
            'calculate=factory()\n'
            'print(calculate(int(input())))\n')


class ConstantDivisorProofs(unittest.TestCase):
    def test_fixed_width_frame_uses_facts_without_erasing_reads(self):
        for divisor in (97, -97, 1, -1, True):
            for mode in ('i64', 'i128'):
                result = transpile(source(divisor), TranspileOptions(arithmetic="python", integer=mode, license='none'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('let class_checked_divisor=', result.rust_source)
                # The never-rebound closure divisor may be read as a proved
                # constant instead of through its lexical cell getter.
                self.assertIn('wrapping_rem(', result.rust_source)
                self.assertIn('wrapping_div(', result.rust_source)

    def test_plain_integer_expressions_use_the_same_lowering(self):
        for mode in ('i64', 'i128'):
            result = transpile('value=int(input())\nprint(value%97,value//-97)\n', TranspileOptions(arithmetic="python", integer=mode, license='none'))
            self.assertTrue(result.success, result.diagnostics)
            self.assertEqual(result.rust_source.count('let class_checked_divisor='), 2)

    def test_zero_and_unknown_divisors_keep_checked_division(self):
        for divisor in (0, False):
            result = transpile(source(divisor), TranspileOptions(arithmetic="python", license='none'))
            self.assertTrue(result.success, result.diagnostics)
            self.assertNotIn('let class_checked_divisor=', result.rust_source)
        result = transpile(source(97).replace('divisor=97', 'divisor=int(input())'), TranspileOptions(arithmetic="python", license='none'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('let class_checked_divisor=', result.rust_source)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ConstantDivisorExecution(unittest.TestCase):
    compare = lexical.LexicalClosureExecutionTests.compare

    def test_negative_floor_and_remainder_in_all_integer_modes(self):
        for divisor in (97, -97, 1, -1, True):
            with self.subTest(divisor=divisor):
                self.compare(source(divisor), tuple(f'{value}\n' for value in (-100001, -98, -97, -1, 0, 1, 97, 98, 100001)))

    def test_left_operand_effect_precedes_uninitialized_divisor_error(self):
        self.compare('def outer(flag):\n'
                     ' if flag:divisor=97\n'
                     ' def effect():\n'
                     '  print("left")\n'
                     '  return -123\n'
                     ' def calculate():return effect()%divisor\n'
                     ' return calculate()\n'
                     'print(outer(int(input())))\n', ('0\n', '1\n'))

    def test_i128_constant_divisors_across_the_64_bit_boundary(self):
        # A dividend that fits 64 bits uses the 64-bit operation; others keep 128 bits.
        program = ('M = 998244353\nN = -7\nx = int(input())\n'
                   'print(x % M, x // M, x % N, x // N, (x * 3) % M, (x - 5) // M)\n')
        inputs = [f'{value}\n' for value in (0, 5, -5, (1 << 63) - 1, -(1 << 63), 1 << 63, -(1 << 63) - 1,
                                              (1 << 100) + 12345, -(1 << 110) - 7, 998244353 * 7)]
        import sys
        with tempfile.TemporaryDirectory(prefix='pytors-divisor-i128-') as directory:
            result = transpile(program, TranspileOptions(arithmetic="python", integer='i128', license='none'))
            self.assertTrue(result.success, result.diagnostics)
            rust = Path(directory) / 'boundary.rs'
            rust.write_text(result.rust_source)
            binary = Path(directory) / 'boundary'
            build = subprocess.run(['rustc', '--edition=2021', '-O', str(rust), '-o', str(binary)], capture_output=True, text=True, timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            for data in inputs:
                with self.subTest(data=data):
                    expected = subprocess.run([sys.executable, '-c', program], input=data, capture_output=True, text=True, timeout=10)
                    actual = subprocess.run([str(binary)], input=data, capture_output=True, text=True, timeout=10)
                    self.assertEqual((actual.stdout, actual.returncode), (expected.stdout, expected.returncode), actual.stderr)

    def test_signed_minimum_and_width_normalized_divisors(self):
        inputs = tuple(f'{value}\n' for value in (-(1<<127), -(1<<63), -1, 0, (1<<127)+1))
        with tempfile.TemporaryDirectory(prefix='pytors-divisor-width-') as directory:
            for divisor in (-1, 1<<64, (1<<128)+1):
                program = source(divisor)
                for mode in ('i64','i128','bigint'):
                    result = transpile(program, TranspileOptions(arithmetic="python", integer=mode, license='none'))
                    self.assertTrue(result.success, result.diagnostics)
                    # Programs lowered with exact wide integers follow Python's values.
                    exact = 'WideInt' in result.rust_source if mode != 'bigint' else None
                    # Input conversion keeps the mode's width, which the exact
                    # reference does not model, so exact runs read fitting inputs.
                    bits = {'i64': 64, 'i128': 128}.get(mode)
                    checked = tuple(data for data in inputs if not exact or -(1 << (bits - 1)) <= int(data) < (1 << (bits - 1)))
                    references = [execute(program, mode, data, exact=exact) for data in checked]
                    rust = Path(directory)/'width.rs'
                    rust.write_text(result.rust_source)
                    for optimized in build_levels(mode):
                        binary = Path(directory)/'width'
                        build = subprocess.run(['rustc','--edition=2021',*(['-O'] if optimized else []),str(rust),'-o',str(binary)], capture_output=True,text=True,timeout=120)
                        self.assertEqual(build.returncode,0,build.stderr)
                        for data, expected in zip(checked,references):
                            with self.subTest(divisor=divisor,mode=mode,optimized=optimized,data=data):
                                actual = subprocess.run([str(binary)],input=data,capture_output=True,text=True,timeout=10,env={**os.environ,'PATH':'/no-python'})
                                self.assertEqual((actual.stdout,actual.returncode),(expected.stdout,expected.returncode),actual.stderr)
                                if expected.exception_type:
                                    self.assertEqual(actual.stderr.splitlines()[-1].split(':')[0],expected.exception_type)
                                else:
                                    self.assertEqual(actual.stderr,'')


if __name__ == '__main__':
    unittest.main()
