"""Format specifications: 3.14 fractional grouping, grouping conflicts, bool type names and percent mappings."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('1234567\n', 'score = int(input())\nprint(format(score, ",._d"))\n'),
    ('1234567\n', "code = int(input())\nprint(f'{code:._x}')\n"),
    ('3 4\n', "points, visits = map(int, input().split())\nfields = {'points': points, 'visits': visits}\nprint('time budget 100%%' % fields)\n"),
    ('3 4\n', "import array\ncounts = list(map(int, input().split()))\nfields = {'points': counts[0]}\nprint('coverage 100%%' % counts)\nprint('time budget 100%%' % fields)\nprint('b %%' % bytes(counts))\nprint('r %%' % range(counts[0]))\nprint('a %%' % array.array('i', counts))\nprint('n %s' % counts)\ntry:\n    print('s %%' % {counts[0]})\nexcept TypeError as error:\n    print(error)\ntry:\n    print('i %%' % counts[0])\nexcept TypeError as error:\n    print(error)\n"),
    ('1\n', "flag = int(input()) > 0\nfor v in [flag, 65, 6.5, 'ab']:\n    for s in ['5d', 'x', '_s', '.2', 'q2', '', '._c', '._b', '.,x', '._q', ',c', '_c', ',x', '_x', ',q', '_q', '_e', ',n', ',%', '._n', ',._d', '_,d', '._s', ',s']:\n        try:\n            print(repr(s), format(v, s))\n        except ValueError as error:\n            print(repr(s), str(error))\n"),
    ('0\n', "flag = int(input()) > 0\ntry:\n    print(format(flag, 's'))\nexcept ValueError as error:\n    print(str(error))\n"),
    ('1234.5 _,\n', 'raw, spec = input().split()\ntry:\n    print(format(float(raw), spec))\nexcept ValueError as error:\n    print(str(error))\n'),
    ('12345 13,_d\n', 'raw, spec = input().split()\ntry:\n    print(format(int(raw), spec))\nexcept ValueError as error:\n    print(str(error))\n'),
    ('abc .2_s\n', 'raw, spec = input().split()\ntry:\n    print(format(raw, spec))\nexcept ValueError as error:\n    print(str(error))\n'),
)


class FormatSpecEdges(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer='i64'))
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


    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_fixed_width_radix(self):
        source = """n = int(input())
print(format(n, 'X'), format(n, '08x'), f'{n:05o}', f'{n:04b}')
"""
        for integer in ('i64', 'i128'):
            bits = int(integer[1:])
            with self.subTest(integer=integer), tempfile.TemporaryDirectory() as directory:
                opts = TranspileOptions(license='none', integer=integer, compact=False)
                result = transpile(source, opts)
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('.unsigned_abs()', result.rust_source)
                self.assertNotIn('fn native_format_integer(', result.rust_source)
                (Path(directory) / 'main.rs').write_text(result.rust_source)
                built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                       capture_output=True, text=True, timeout=600)
                self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                for value in (0, 7, -7, 255, -255, 1 << (bits - 2), -(1 << (bits - 1))):
                    with self.subTest(value=value):
                        stdin = str(value) + '\n'
                        expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True,
                                                  text=True, timeout=60)
                        actual = subprocess.run([str(Path(directory) / 'main')], input=stdin,
                                                capture_output=True, text=True, timeout=60)
                        self.assertEqual(actual.returncode, expected.returncode)
                        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
