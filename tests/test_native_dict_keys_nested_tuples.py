"""dict(obj) prefers keys()/__getitem__, and nested runtime-length tuples compare in class frames."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''log = []
class Source:
    def keys(self):
        log.append('keys')
        return [1, 5]
    def __getitem__(self, index):
        log.append(('get', index))
        return index * 10
    def __iter__(self):
        return iter([(2, 3)])
class Pairs:
    def __iter__(self):
        return iter([(7, 8), (9, 10)])
print(dict(Source()), log)
print(dict(Pairs()))
class Named:
    def __init__(self, data):
        self.data = data
    def keys(self):
        return list(self.data)
    def __getitem__(self, key):
        return self.data[key].upper()
print(dict(Named({'a': 'x', 'b': 'y'})))
from random import Random

n = Random(0).randrange(3)
a = tuple(range(n))
print((a,) == (a,))

n = Random(0).randrange(3)
print(min((tuple(range(n)),), (tuple(range(n + 1)),)))
'''


class DictKeysNestedTuples(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64',):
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
