"""bytearray item/slice deletion, pop, insert, remove and extend from integer iterables."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '6\n', "b=bytearray(b'ABCDEF')\ntry:\n    del b[10]\nexcept IndexError as e:\n    print(e)\ndel b[1]\nprint(b)\ndel b[::2]\nprint(b)\ndel b[-1:]\nprint(b)\nn = int(input())\nc = bytearray(range(65, 65 + n))\ndel c[n - 1], c[0]\nprint(c)\n"),
    ('bigint', '4\n', "b=bytearray(b'ABCDEF')\ntry:\n    del b[10]\nexcept IndexError as e:\n    print(e)\ndel b[1]\nprint(b)\ndel b[::2]\nprint(b)\ndel b[-1:]\nprint(b)\nn = int(input())\nc = bytearray(range(65, 65 + n))\ndel c[n - 1], c[0]\nprint(c)\n"),
    ('i64', '', "b=bytearray(b'ABC')\nprint(b.pop(),b)\nc=bytearray(b'AB'); c.insert(-10, 67); c.insert(10,68); print(c, c.pop(0), c.pop(-1)); print(c); c.remove(66); print(c)\nc.extend([66,67]); c.extend(range(65,68)); c.extend((1,2)); print(c)\ndef t(f):\n    try:\n        print(f())\n    except IndexError as e:\n        print('IndexError', e)\n    except ValueError as e:\n        print('ValueError', e)\n    except TypeError as e:\n        print('TypeError', e)\nt(lambda: bytearray().pop())\nt(lambda: b.pop(5))\nt(lambda: b.insert(0, 256))\nt(lambda: b.remove(9))\nt(lambda: b.remove(300))\nt(lambda: b.extend([1, 300]))\nt(lambda: b.extend(5))\nprint(b)\n"),
    ('bigint', '', "b=bytearray(b'ABC')\nprint(b.pop(),b)\nc=bytearray(b'AB'); c.insert(-10, 67); c.insert(10,68); print(c, c.pop(0), c.pop(-1)); print(c); c.remove(66); print(c)\nc.extend([66,67]); c.extend(range(65,68)); c.extend((1,2)); print(c)\ndef t(f):\n    try:\n        print(f())\n    except IndexError as e:\n        print('IndexError', e)\n    except ValueError as e:\n        print('ValueError', e)\n    except TypeError as e:\n        print('TypeError', e)\nt(lambda: bytearray().pop())\nt(lambda: b.pop(5))\nt(lambda: b.insert(0, 256))\nt(lambda: b.remove(9))\nt(lambda: b.remove(300))\nt(lambda: b.extend([1, 300]))\nt(lambda: b.extend(5))\nprint(b)\n"),
)


class ByteArrayMutations(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_resize_updates_aliases_after_size_validation(self):
        from test_native_exception_handlers import compare

        compare(self, '''data = bytearray(b'xyz')
alias = data
def size(value):
    print('size', value)
    return value
print(data.resize(size(5)), alias)
print(data.resize(size(1)), alias is data, alias)
try:
    data.resize(size(-2))
except ValueError as error:
    print(str(error), alias)
try:
    data.resize(size(2.5))
except TypeError as error:
    print(str(error), alias)
try:
    data.resize(size(2), extra=size(3))
except TypeError as error:
    print(str(error), alias)
print(data.resize(False), alias)
''', '')

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_resize_rejects_size_outside_host_index_width(self):
        from test_native_exception_handlers import compare

        compare(self, '''data = bytearray(b'x')
try:
    data.resize(1 << 80)
except OverflowError as error:
    print(str(error), data)
''', '', integers=('i128', 'bigint'))

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
