"""Compare typed array slice writes with CPython 3.14."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

MUTATION = """
from array import array
a = array('i', [1, 2])
alias = a
a[1:] = array('i', [30, 40])
print(list(alias))
a[1:0] = array('i', [5, 6])
a[-2:] = array('i', [70])
print(list(alias))
a[::-1] = alias
print(list(alias))
a[1:2] = alias
a[:] = a
print(list(alias))
a[::2] = array('i', [11, 12, 13, 14])
print(list(alias))
a[4:0:-2] = array('i')
a[:2:2] = array('i')
print(list(alias))
a[slice(None, None, -1)] = array('i', [8, 9, 10, 11])
print(list(alias))
a[2:] += array('i', [12])
print(list(alias))
"""

ERRORS = """
from array import array
def rhs(a):
    print('rhs')
    return a
def owner(a):
    print('owner')
    return a
def bound(n):
    print('bound', n)
    return n
def bad_bound():
    print('bad bound')
    return 'x'
a = array('i', [1, 2, 3, 4])
try:
    owner(a)[bad_bound():bound(2):bound(0)] = rhs([])
except ValueError as error:
    print(str(error))
try:
    a[bad_bound():] = array('I', [8])
except TypeError as error:
    print(str(error))
try:
    a[::2] = [8]
except TypeError as error:
    print(str(error))
try:
    a[::2] = array('I', [8])
except TypeError as error:
    print(str(error))
try:
    a[::2] = array('i', [8])
except ValueError as error:
    print(str(error))
print(list(a))
same = int(input()) != 0
b = array('i', [9, 8]) if same else array('I', [7, 6])
try:
    a[1:3] = b
except TypeError as error:
    print(str(error))
print(list(a))
"""

PACKED = """
from array import array
wide = 1 << HEIGHT
u = array('w', 'abcde')
u[wide:-wide:-2] = array('w', 'XYZ')
u[0:4:2] = array('w')
print(u.tounicode())
x = array('d', [1., -0., 5.])
x[1:wide] = array('d', [-0., 4.])
print(list(x))
x[-wide:wide:wide] = array('d', [9.])
print(list(x))
"""


@unittest.skipUnless(shutil.which('rustc') and shutil.which('python3.14'), 'Rust and CPython 3.14 are required')
class ArraySliceAssignmentTests(unittest.TestCase):
    def compare(self, source, *, integer='i64', stdins=('',), string_mode='ascii'):
        options = TranspileOptions(license='none', integer=integer, string_mode=string_mode, compact=False)
        result = transpile(source, options)
        self.assertTrue(result.success, result.diagnostics)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=folder,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr)
            for stdin in stdins:
                expected = subprocess.run(['python3.14', '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                self.assertEqual(expected.returncode, 0, expected.stderr)
                actual = subprocess.run([str(folder / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                self.assertEqual((actual.returncode, actual.stdout, actual.stderr),
                                 (expected.returncode, expected.stdout, expected.stderr))

    def test_mutation_and_aliases(self):
        self.compare(MUTATION)

    def test_error_order_and_joined_typecodes(self):
        self.compare(ERRORS, stdins=('0\n', '1\n'))

    def test_packed_character_and_float_buffers(self):
        for mode, height in (('i128', 125), ('bigint', 300)):
            with self.subTest(mode=mode):
                self.compare(PACKED.replace('HEIGHT', str(height)), integer=mode, string_mode='unicode')


if __name__ == '__main__':
    unittest.main()
