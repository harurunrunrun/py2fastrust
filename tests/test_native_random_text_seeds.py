"""random seeds from str (versions 1 and 2, SHA-512), bytes and float values."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''import random
from random import Random
print(Random("route").getrandbits(8), Random(b'ab').getrandbits(16), Random(1.5).getrandbits(16), Random(-2.25).getrandbits(16), Random('').getrandbits(8))
print(Random('café あ' * 30).random(), Random(0.0).getrandbits(8), Random(float('inf')).getrandbits(8))
r = Random()
r.seed('x', version=1)
print(r.getrandbits(8))
r.seed(b'xyz', 1)
print(r.getrandbits(8))
random.seed('global')
print(random.randrange(1000))
'''


class RandomTextSeeds(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64',):
            with self.subTest(integer=integer):self.check(integer)

    def check(self, integer):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer, string_mode='unicode'))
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
