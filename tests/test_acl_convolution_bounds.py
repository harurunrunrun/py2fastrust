"""The bundled convolution is exact at the largest transform its modulus allows."""
from importlib.resources import files
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


# 257 - 1 = 2**8, so 256 is the largest power-of-two transform length. Both
# lengths exceed 60, so the transform is used instead of the naive product.
SOURCE = '''from atcoder.convolution import convolution
mod = 257
for n, m in ((61, 61), (64, 65), (100, 100), (70, 187), (128, 129)):
    a = [(i * 7 + 3) % mod for i in range(n)]
    b = [(i * 5 + 11) % mod for i in range(m)]
    naive = [0] * (n + m - 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            naive[i + j] = (naive[i + j] + x * y) % mod
    print(n, m, convolution(mod, a, b) == naive)
'''


class AclConvolutionBounds(unittest.TestCase):
    def expected(self):
        return ''.join(f'{n} {m} True\n' for n, m in ((61, 61), (64, 65), (100, 100), (70, 187), (128, 129)))

    def test_bundled_python_source(self):
        vendor = str(files('py2fastrust').joinpath('vendor', 'ac_library_python'))
        result = subprocess.run([sys.executable, '-I', '-c', f'import sys;sys.path.insert(0,{vendor!r})\n' + SOURCE],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual((result.returncode, result.stdout), (0, self.expected()), result.stderr)

    def test_random_lengths_and_moduli_match_the_naive_product(self):
        import random
        import sys as system
        vendor = str(files('py2fastrust').joinpath('vendor', 'ac_library_python'))
        system.path.insert(0, vendor)
        try:
            from atcoder.convolution import convolution, convolution_mod
            from atcoder.modint import ModContext, Modint
        finally:
            system.path.remove(vendor)
        generator = random.Random(5)
        for mod in (193, 257, 7681, 12289, 998244353, 754974721, 167772161, 469762049):
            limit = (mod - 1) & -(mod - 1)
            for _ in range(12):
                n = generator.randint(1, min(300, limit))
                m = generator.randint(1, min(300, limit - n + 1))
                a = [generator.randrange(mod) for _ in range(n)]
                b = [generator.randrange(mod) for _ in range(m)]
                naive = [0] * (n + m - 1)
                for i, x in enumerate(a):
                    for j, y in enumerate(b):
                        naive[i + j] = (naive[i + j] + x * y) % mod
                with self.subTest(mod=mod, n=n, m=m):
                    self.assertEqual(convolution(mod, a, b), naive)
                    with ModContext(mod):
                        values = convolution_mod(list(map(Modint, a)), list(map(Modint, b)))
                        self.assertEqual([value.val() for value in values], naive)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_transpiled_program(self):
        result = transpile(SOURCE, TranspileOptions(arithmetic='python', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        with tempfile.TemporaryDirectory(prefix='pytors-acl-bounds-') as directory:
            path = Path(directory) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            run = subprocess.run([str(path.with_suffix(''))], capture_output=True, text=True, timeout=60)
            self.assertEqual((run.returncode, run.stdout), (0, self.expected()), run.stderr)


if __name__ == '__main__':
    unittest.main()
