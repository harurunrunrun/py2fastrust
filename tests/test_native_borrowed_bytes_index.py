"""Indexing a bytes local reads it in place and keeps Python results and errors."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''import sys

def pick(k):
    return k + 1

def main():
    data = sys.stdin.buffer.read().split()
    n = int(data[0])
    total = 0
    for i in range(n):
        text = data[1 + i]
        for j in range(len(text)):
            if text[j] == 49:
                total += j
            total += text[-1 - j] % 7
        total += text[pick(0)] if len(text) > 1 else 0
        text = data[0]
        total += text[0]
    print(total)
    last = data[n]
    print(last[len(last) - 1 - n])
    print(last[len(last) + n - 3])

main()
'''


# A class definition selects the class-scope backend for the same program.
CLASS_PROGRAM = "class Marker:\n    pass\n\n\n" + PROGRAM


class BorrowedBytesIndex(unittest.TestCase):
    def test_i64(self):
        self.compare('3\n0110100\n1\n1001110011\n')
        # The second index is out of range: IndexError after the first print.
        self.compare('3\n0110100\n1\n10\n')

    def test_class_scope(self):
        for integer in ('i64', 'bigint'):
            self.compare('3\n0110100\n1\n1001110011\n', integer, CLASS_PROGRAM)
            self.compare('3\n0110100\n1\n10\n', integer, CLASS_PROGRAM)

    def test_bigint(self):
        self.compare('3\n0110100\n1\n1001110011\n', 'bigint')
        self.compare('3\n0110100\n1\n10\n', 'bigint')

    def test_borrowed_bytes_and_text_arguments(self):
        program = """class Marker:
    pass

def lookup(text, raw, offset):
    print(len(text), len(raw))
    print(text[offset], raw[offset + 1], text[-1], raw[-2])

offset = int(input())
lookup("abcde", b"vwxyz", offset)
"""
        self.compare('1\n', program=program, parameter=True)
        self.compare('4\n', program=program, parameter=True)
        self.compare('1\n', program=program.replace('"abcde"', '"aé🙂𐀀e"'),
                     parameter=True, string_mode='unicode')

    def test_integer_conversion_of_a_borrowed_bytes_slice(self):
        program = """class Marker:
    pass

def parse(text, start, stop):
    return int(text[start:stop:1])

first, last = map(int, input().split())
print(parse(b"  -1234  ", first, last))
"""
        for data in ('1 7\n','-7 99\n','100 100\n','4 3\n'):
            self.compare(data, program=program, decimal_slice=True)

    def compare(self, data, integer='i64', program=PROGRAM, parameter=False, string_mode='ascii',
                decimal_slice=False):
        result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer=integer,
                                                     string_mode=string_mode))
        self.assertTrue(result.success, result.diagnostics)
        if program is PROGRAM:
            self.assertNotIn('ClassScope', result.rust_source)
            self.assertRegex(result.rust_source, r'=&native_var_[0-9]+;')
        elif parameter:
            self.assertRegex(result.rust_source, r':&Vec<u8>=&\(class_argument_\d+\)')
            self.assertRegex(result.rust_source, r':&(?:String|NativeText)=&\(class_argument_\d+\)')
            self.assertRegex(result.rust_source, r'\(&\(class_argument_\d+\)\)\.len\(\)')
        elif decimal_slice:
            self.assertRegex(result.rust_source, r'class_parse_bytes\(&class_temp_\d+\[')
        else:
            self.assertIn(':&Vec<u8>=native_at(', result.rust_source)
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
        self.assertEqual(actual.returncode, expected.returncode)
        self.assertEqual(actual.stderr.strip().splitlines()[-1:], expected.stderr.strip().splitlines()[-1:])


if __name__ == '__main__':
    unittest.main()
