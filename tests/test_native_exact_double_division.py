"""int / int keeps CPython's correctly rounded results around the exact-double range."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


VALUES = '''[0, 1, -1, 2, 3, -7, 10, 49, 3 ** 33, 2 ** 53 - 1, 2 ** 53, 2 ** 53 + 1, -(2 ** 53), -(2 ** 53) - 1,
          2 ** 54 + 3, 2 ** 62 + 12345, -(2 ** 62) - 999, 9007199254740993, 4611686018427387903]'''

DIRECT = '''def main():
    values = ''' + VALUES + '''
    out = []
    for a in values:
        for b in values:
            if b != 0:
                out.append(repr(a / b))
    print(" ".join(out))
    total = 0.0
    for k in range(1, 2000):
        total += (k * 7919 - 1000) / (k + 3)
    print(repr(total))
main()
'''

CLASS = '''class Ratio:
    def __init__(self, a, b):
        self.a = a
        self.b = b

    def value(self):
        return self.a / self.b


def main():
    values = ''' + VALUES + '''
    out = []
    for a in values:
        for b in values:
            if b != 0:
                out.append(repr(Ratio(a, b).value()))
    print(" ".join(out))
    try:
        print(Ratio(1, 0).value())
    except ZeroDivisionError as error:
        print("ZeroDivisionError", error)
main()
'''


class ExactDoubleDivision(unittest.TestCase):
    def compare(self, program, integer):
        result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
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

    def test_fixed_widths(self):
        for integer in ('i64', 'i128'):
            with self.subTest(integer=integer):
                self.compare(DIRECT, integer)
                self.compare(CLASS, integer)

    def test_bigint(self):
        self.compare(DIRECT, 'bigint')
        self.compare(CLASS, 'bigint')


if __name__ == '__main__':
    unittest.main()
