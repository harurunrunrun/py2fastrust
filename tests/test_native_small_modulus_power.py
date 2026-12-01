"""Three-argument pow with a modulus below 2^32 reduces with a Barrett
reciprocal; results, inverses and errors match CPython."""
import random
import shutil
import unittest

import test_native_mapping_mutations as execution


def program():
    generator = random.Random(20261201)
    moduli = [1, 2, 3, 7, 65536, 998244353, 1000000007, 4294967291, 4294967295,
              4294967296, 4294967297, (1 << 61) - 1]
    cases = []
    for modulus in moduli:
        for sign in (1, -1):
            for _ in range(12):
                if generator.random() < 0.3:
                    base = generator.randrange(-10 ** 18, 10 ** 18)
                else:
                    base = generator.randrange(-5, modulus + 5)
                exponent = generator.randrange(-3, 10 ** 6) if generator.random() < 0.5 else generator.randrange(0, 40)
                cases.append((base, exponent, sign * modulus))
    cases += [(6, -1, 9), (0, -1, 7), (5, -1, 1), (5, -2, -1), (3, -1, 4294967295),
              (4294967294, -1, 4294967295), (-7, -3, 4294967291), (12, -1, 18), (3, -5, 4294967296), (0, 0, 5)]
    return (f'cases = {cases!r}\n'
            'for b, e, m in cases:\n'
            '    try:\n'
            '        print(pow(b, e, m))\n'
            '    except ValueError as error:\n'
            '        print(error)\n'
            'print(pow(5, 3, 0))\n')


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class SmallModulusPower(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_matches_cpython(self):
        self.compare(program())


if __name__ == '__main__':
    unittest.main()
