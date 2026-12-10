"""Differential tests for typed slice keys in source item protocols."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class SourceSliceItems(unittest.TestCase):
    def check_program(self, source, inputs=('',), reference=None, integers=('i64', 'i128', 'bigint')):
        for integer in integers:
            with self.subTest(integer=integer), tempfile.TemporaryDirectory() as directory:
                result = transpile(source, TranspileOptions(license='none', arithmetic='python', integer=integer))
                self.assertTrue(result.success, result.diagnostics)
                rust = Path(directory) / 'main.rs'
                binary = rust.with_suffix('')
                rust.write_text(result.rust_source)
                built = subprocess.run(['rustc', '--edition=2021', '-O', '-Dwarnings', str(rust), '-o', str(binary)],
                                       capture_output=True, text=True, timeout=600)
                self.assertEqual(built.returncode, 0, built.stderr)
                for data in inputs:
                    expected = subprocess.run([sys.executable, '-c', reference or source], input=data,
                                              capture_output=True, text=True, timeout=60, check=True)
                    actual = subprocess.run([str(binary)], input=data, capture_output=True, text=True, timeout=60)
                    self.assertEqual((actual.returncode, actual.stdout, actual.stderr), (0, expected.stdout, ''))

    def test_source_methods_receive_slices_in_evaluation_order(self):
        self.check_program("""class Window:
    def __getitem__(self, key):
        return key.start, key.stop, key.step, key.indices(9)
    def __setitem__(self, key, value):
        print(key.indices(9), value)
    def __delitem__(self, key):
        print(key.indices(9))

def observed(number):
    print(number, end=' ')
    return number

window = Window()
print(window[observed(-3):observed(8):observed(2)])
window[observed(2):observed(8)] = observed(42)
del window[observed(6)::-2]
""")

    def test_slice_indices_arbitrary_width_and_errors(self):
        program = """class Window:
    def __getitem__(self, key):
        n = int(input())
        try:
            print(key.indices(n))
        except ValueError as error:
            print(error)

window = Window()
window[::-1]
window[::0]
window[-3:2:-4]
"""
        self.check_program(program, ('0\n1\n-1\n', '3\n-1\n0\n'))
        self.check_program(program, ('10000000000000000000000000000000000000000000\n0\n1\n',),
                           integers=('bigint',))

    def test_sortedlist_slices_across_chunks_match_sorted_python_list(self):
        body = """items = make_items()
alias = items
step = int(input())
print(items[1:4:2], items[997:1007:step], items[-1:995:-2], items[2:2])
del items[998:1009:step]
del items[-1:1007:-3]
print(len(alias), alias[995:1009], alias[-4:])
del items[:]
print(list(alias))
"""
        source = 'from sortedcontainers import SortedList\ndef make_items(): return SortedList(range(1020))\n'
        reference = 'def make_items(): return list(range(1020))\n'
        self.check_program(source + body, ('2\n', '-2\n'), reference + body)
