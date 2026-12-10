"""Native hexadecimal floats round to the same binary64 value as CPython."""
import random
import shutil
import unittest

import test_native_stdio as stdio_tests


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class FloatFromhexTests(unittest.TestCase):
    setUpClass = classmethod(stdio_tests.NativeStdioTests.setUpClass.__func__)
    tearDownClass = classmethod(stdio_tests.NativeStdioTests.tearDownClass.__func__)
    compile = stdio_tests.NativeStdioTests.compile
    differential = stdio_tests.NativeStdioTests.differential

    def test_hexadecimal_rounding_and_diagnostics(self):
        samples = [
            '0x1.8p+2', '+0X.8P+1', '-.8', 'A.B', '0x12.', ' .f ', '-0',
            '1.00000000000008p0', '1.0000000000000800000000001p0', '1.00000000000018p0',
            '1.fffffffffffff7p1023', '1.fffffffffffff8p1023', '1p1024', '-1p1024x',
            '1p-1075', '-1p-1075', '1.00000000000001p-1075', '3p-1075', '5p-1075',
            '0.fffffffffffff8p-1022', '0.fffffffffffff7p-1022', '1p-1074',
            '1p+' + '9' * 90, '-1p-' + '9' * 90, '-0p+' + '9' * 90,
            '0.' + '0' * 3000 + '8p12001', '0x' + '0' * 3000 + '8p-1078',
            '+INF', '-InFiNiTy', ' NaN ', '-nan\v', '\v+inf\f',
            '', ' \t\v', '.', '+', '0x', '0x.', '1p', '1p+', '1.2.3', '1_2p3', '1p_3',
            '1p2.0', '1\x00', 'nan\x00', 'é1', '\N{NO-BREAK SPACE}1', '1\N{NO-BREAK SPACE}',
        ]
        generator = random.Random(404)
        for _ in range(256):
            digits = ''.join(generator.choices('0123456789abcdef', k=generator.randrange(1, 256)))
            point = generator.randrange(len(digits) + 1)
            exponent = generator.choice((-1075, -1074, -1022, 1023, generator.randrange(-1800, 1400)))
            samples.append(f'{generator.choice(("", "+", "-"))}0x{digits[:point]}.{digits[point:]}p{exponent}')
        data = (str(len(samples)) + '\n' + '\n'.join(samples) + '\n').encode()
        self.differential("""print(float.fromhex('0x1.8p+2'))
for _ in range(int(input())):
    text = input()
    try:
        print(float.fromhex(text).hex())
    except ValueError as error:
        print('ValueError', error)
    except OverflowError as error:
        print('OverflowError', error)
""", inputs=(data,), profiles=(False, True), string_mode='unicode')

    def test_type_and_argument_errors_preserve_observation_order(self):
        self.differential("""from builtins import float as parse_type
def owner():
    print('owner')
    return parse_type
def mark(value):
    print('argument', value)
    return value
print(owner().fromhex(mark('a')), (0.0).fromhex('2'))
try:
    print(parse_type.fromhex(mark(1)))
except TypeError as error:
    print(error)
try:
    parse_type.fromhex(mark('a'), mark('b'))
except TypeError as error:
    print(error)
try:
    parse_type.fromhex(string=mark('c'))
except TypeError as error:
    print(error)
try:
    parse_type.fromhex()
except TypeError as error:
    print(error)
""", profiles=(False, True))
