"""Truth tests of int & int read the operands in place and keep Python results."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''class Box:
    def __init__(self, mask):
        self.mask = mask

def main():
    trace = []
    def at(label, value):
        trace.append(label)
        return value
    big = 1 << 200
    values = [0, 1, 2, 3, -1, -2, 5, big, big + 1, big - 1, -big, -big - 1, (1 << 70) | 4, 1 << 64, (1 << 127) - 1]
    hits = []
    for x in values:
        row = 0
        for y in values:
            row = row * 2 + (1 if x & y else 0)
            if not (x & y):
                row += 1000
        hits.append(row)
    print(hits)
    box = Box(big | 8)
    seen = 0
    for t in [3, 200, 201, 64]:
        bit = 1 << t
        if box.mask & bit:
            print("has", t)
        else:
            box.mask |= bit
        seen += 1 if (box.mask & bit) and seen >= 0 else 0
    print(seen, box.mask & 15)
    if at("left", big) & at("right", 1 << 200):
        print(trace)
    n = big | 7
    count = 0
    while n & 7:
        n -= 1
        count += 1
    print(count, n & 7 or "zero")
main()
'''


COUNT = '''def main():
    big = 1 << 200
    values = [0, 1, 3, -1, -6, 255, big - 1, big | 5, -big, -big + 3, (1 << 64) - 1, 1 << 127, (1 << 70) + 9]
    out = []
    for x in values:
        for y in values:
            out.append((x & y).bit_count())
    print(out)
    print((big - 1 & (1 << 150) - 1).bit_count(), (values[2] & values[3]).bit_count())
main()
'''

# A module script without functions uses the direct integer backend.
SCRIPT_COUNT = '''big = 1 << 200
a = int(input())
b = int(input())
print((a & b).bit_count(), (big - 1 & a).bit_count(), (a & -b).bit_count(), (-a & -b).bit_count())
'''

# A class definition selects the class-scope backend for the same program.
CLASS_COUNT = "class Marker:\n    pass\n\n\n" + COUNT


class BitandTruth(unittest.TestCase):
    def test_bit_count(self):
        self.compare('bigint', True, COUNT, 'bitand_count(')
        self.compare('bigint', True, CLASS_COUNT, 'bitand_count(')
        for data in ('6\n3\n', '%d\n%d\n' % (2 ** 300 - 1, 2 ** 260 + 2 ** 70 + 5), '-12345678901234567890\n987654321987654321987\n'):
            self.compare('bigint', True, SCRIPT_COUNT, 'native_temp', data)

    def compare(self, integer, marker, program=PROGRAM, name='bitand_truth(', data=''):
        result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        self.assertEqual(name in result.rust_source, marker)
        if program is SCRIPT_COUNT:self.assertIn('.bitand_count(', result.rust_source)
        expected = subprocess.run([sys.executable, '-c', program], input=data, capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input=data, capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)

    def test_bigint(self):
        self.compare('bigint', True)


if __name__ == '__main__':
    unittest.main()
