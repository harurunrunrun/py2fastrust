"""functools.cache wrappers: cache_clear() and direct cache_info() field reads."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from functools import cache, lru_cache
@cache
def rank(x):
    return x + 1
print(rank(3))
rank(3)
print(rank.cache_info().hits, rank.cache_info().misses, rank.cache_info().currsize, rank.cache_info().maxsize)
rank.cache_clear()
print(rank.cache_info().hits, rank.cache_info().currsize)
rank(4); rank(5); rank(4)
print(rank.cache_info().hits, rank.cache_info().misses, rank.cache_info().currsize)
@lru_cache(maxsize=None)
def unused(a, b):
    return a * b
unused.cache_clear()
print(unused.cache_info().currsize, unused.cache_info().misses)
'''


class FunctionCacheMethods(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64', 'bigint'):
            with self.subTest(integer=integer):self.check(integer)

    def check(self, integer):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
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
