"""Builtin hash() on int, bool, None and tuples matches CPython's values."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''print(hash(5), hash((2, 3)))
print(hash(-1), hash(True), hash(None), hash((1, (None, False), -7)))
xs = [(i, i * i) for i in range(3)]
print([hash(x) for x in xs], hash(2 ** 62 + 5), hash(-(2 ** 61)))
seen = set()
for s in [(1, 2), (2, 1), (1, 2)]:
    seen.add(s)
    print(hash(s) % 1000, len(seen))
'''


class BuiltinHash(unittest.TestCase):
    def test_modes(self):
        for integer in ('i64', 'i128', 'bigint'):
            with self.subTest(integer=integer):self.check(integer)

    def check(self, integer):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
