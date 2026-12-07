"""reversed() over dicts and their keys/values/items views (dictreviter)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from collections import Counter, defaultdict
d = {1: "a", 2: "b", 3: "c"}
del d[2]
d[4] = "d"
print(list(reversed({1: "a", 2: "b"}.items())))
print(list(reversed(d)), list(reversed(d.keys())), list(reversed(d.values())), list(reversed(d.items())))
it = reversed(d)
print(next(it))
d[9] = "z"
try:
    print(next(it))
except RuntimeError as e:
    print('RuntimeError', e)
print(list(reversed(Counter('abca'))), list(reversed(defaultdict(int, {5: 1, 6: 2}).items())))
for k, v in reversed(d.items()):
    print(k, v, end=';')
print()
'''


class ReversedMappings(unittest.TestCase):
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
