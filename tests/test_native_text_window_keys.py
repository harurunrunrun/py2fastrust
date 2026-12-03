"""Dictionary queries keyed by a str slice borrow the slice and keep Python results."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from collections import Counter
def main():
    d = {"ab": 1, "": 7, "xyz": 3, "abcdefghijklmnopqrstuvwxyz0123": 9}
    t = "xabcxyz"
    long = "abcdefghijklmnopqrstuvwxyz0123456"
    print(d.get(t[1:3]), d.get(t[4:]), d.get(t[5:2]), d.get(t[-3:], -1), d.get(t[:99], "no"), d.get(long[:30]))
    print(t[1:3] in d, t[0:2] in d, t[3:3] in d, t[-3:] not in d, long[0:30] in d)
    c = Counter(["ab", "ab", "q"])
    print(c.get(t[1:3]), c.get(t[0:1], 0), t[1:3] in c)
    hits = 0
    for j in range(len(t)):
        for k in range(1, 5):
            if d.get(t[j:j + k]) is not None:
                hits += 1
            if t[j:j + k] in d:
                hits += 10
    print(hits)
main()
'''

# Bounds beyond the machine range clamp like any other bound (bigint mode only).
HUGE = '''d = {"": 7, "xa": 2}
t = "xabc"
print(d.get(t[2 ** 70:]), t[-2 ** 70:2] in d, d.get(t[-2 ** 70:2 ** 70]))
'''


class TextWindowKeys(unittest.TestCase):
    def compare(self, integer, program=PROGRAM):
        result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        self.assertIn('get_text(', result.rust_source)
        if program is PROGRAM:self.assertIn('contains_text(', result.rust_source)
        expected = subprocess.run([sys.executable, '-c', program], capture_output=True, text=True, timeout=60)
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

    def test_i64(self):
        self.compare('i64')

    def test_bigint(self):
        self.compare('bigint')
        self.compare('bigint', HUGE)


if __name__ == '__main__':
    unittest.main()
