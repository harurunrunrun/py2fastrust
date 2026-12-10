"""array.array deletion, count/index/remove/insert/buffer_info, tolist() lists and rich comparisons."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from array import array\nrow=array("i",[3,7,9])\nprint(row.tolist()[:2])\n'),
    ('i64', '', 'from array import array\nrow=array("i",[3,7])\ndel row[0]\nprint(list(row))\n'),
    ('i64', '', 'from array import array\nrow=array("i",[3,4,5,6,7])\ndel row[1::2]\nprint(list(row))\n'),
    ('i64', '', 'from array import array\nprint(array("i",[7,7]).count(7))\n'),
    ('i64', '', 'from array import array\nprint(array("i",[3,7]).index(7))\n'),
    ('i64', '', 'from array import array\nrow=array("i",[3,7])\nrow.remove(3)\nprint(list(row))\n'),
    ('i64', '', 'from array import array\nrow=array("i",[3,7])\nrow.insert(1,5)\nprint(list(row))\n'),
    ('i64', '', 'from array import array\nprint(array("i",[3,7]).buffer_info()[1])\n'),
    ('i64', '', 'from array import array\nprint(array("i",[3,7])==array("i",[3,7]))\n'),
    ('i64', '', 'from array import array\nprint(array("i",[3,7])==array("d",[3.0,7.0]))\n'),
    ('i64', '4\n', "from array import array\nn = int(input())\nrow = array('i', range(10))\ndel row[n]\ndel row[-1]\nprint(row)\ndel row[1:n:2]\nprint(row)\ndel row[::-3]\nprint(row)\ndel row[100:]\ntry:\n    del row[50]\nexcept IndexError as error:\n    print(str(error))\ntry:\n    del row[::n - n]\nexcept ValueError as error:\n    print(str(error))\nf = array('d', [1.5, 2.5, 3.5])\ndel f[0:2]\nprint(f, row)\n"),
    ('bigint', '3\n', "from array import array\nn = int(input())\nrow = array('i', range(10))\ndel row[n]\ndel row[-1]\nprint(row)\ndel row[1:n:2]\nprint(row)\ndel row[::-3]\nprint(row)\ndel row[100:]\ntry:\n    del row[50]\nexcept IndexError as error:\n    print(str(error))\ntry:\n    del row[::n - n]\nexcept ValueError as error:\n    print(str(error))\nf = array('d', [1.5, 2.5, 3.5])\ndel f[0:2]\nprint(f, row)\n"),
    ('i64', '3\n', "from array import array\nn = int(input())\na = array('i', [3, 7, 3, n, 7])\nprint(a.count(3), a.count(3.0), a.count(True), a.count(n), a.index(7), a.index(3, 1), a.index(3, -3), a.index(7, -100, 2))\nfor value, start, stop in [(9, 0, 9), (3, 3, 9), (7, 2, 4), (7, 10 ** 15, 9), (3, 1, -2)]:\n    try:\n        print(a.index(value, start, stop))\n    except ValueError as error:\n        print(str(error))\na.remove(7)\nprint(a)\ntry:\n    a.remove(99)\nexcept ValueError as error:\n    print(str(error))\na.insert(0, n)\na.insert(-1, 11)\na.insert(-100, 12)\na.insert(100, 13)\nprint(a, a.buffer_info()[1], len(a))\ntry:\n    a.insert(1, 2 ** 40)\nexcept OverflowError as error:\n    print(str(error))\nf = array('d', [1.5, float('nan'), 2.0])\nprint(f.count(float('nan')), f.count(2), f.index(2), f.count(1.5))\nf.insert(1, n)\nprint(f)\n"),
    ('bigint', '7\n', "from array import array\nn = int(input())\na = array('i', [3, 7, 3, n, 7])\nprint(a.count(3), a.count(3.0), a.count(True), a.count(n), a.index(7), a.index(3, 1), a.index(3, -3), a.index(7, -100, 2))\nfor value, start, stop in [(9, 0, 9), (3, 3, 9), (7, 2, 4), (7, 10 ** 15, 9), (3, 1, -2)]:\n    try:\n        print(a.index(value, start, stop))\n    except ValueError as error:\n        print(str(error))\na.remove(7)\nprint(a)\ntry:\n    a.remove(99)\nexcept ValueError as error:\n    print(str(error))\na.insert(0, n)\na.insert(-1, 11)\na.insert(-100, 12)\na.insert(100, 13)\nprint(a, a.buffer_info()[1], len(a))\ntry:\n    a.insert(1, 2 ** 40)\nexcept OverflowError as error:\n    print(str(error))\nf = array('d', [1.5, float('nan'), 2.0])\nprint(f.count(float('nan')), f.count(2), f.index(2), f.count(1.5))\nf.insert(1, n)\nprint(f)\n"),
    ('i64', '4\n', "from array import array\nn = int(input())\nrow = array('d', [3, 7, 9, n])\nvalues = row.tolist()\nvalues.append(1.5)\nprint(row.tolist()[:2], values, row.tolist()[::-1], sum(array('i', [n, 2]).tolist()[1:]))\n"),
    ('i64', '4\n', "from array import array\nn = int(input())\na = array('i', [3, 7, n])\nb = array('d', [3.0, 7.0, float(n)])\nc = array('i', [3, 8])\nd = array('d', [float('nan')])\nprint(a == b, a != b, a < c, a <= c, c > a, a >= c, a == c, d == d, d != d, d < d)\nprint(array('i') == array('d'), array('i', [1]) < array('i', [1, 0]), array('b', [1, 2]) > array('B', [1]))\nprint(a == [3, 7, n], a != (3,))\ntry:\n    print(a < [1])\nexcept TypeError as error:\n    print(str(error))\n"),
    ('bigint', '5\n', "from array import array\nn = int(input())\na = array('i', [3, 7, n])\nb = array('d', [3.0, 7.0, float(n)])\nc = array('i', [3, 8])\nd = array('d', [float('nan')])\nprint(a == b, a != b, a < c, a <= c, c > a, a >= c, a == c, d == d, d != d, d < d)\nprint(array('i') == array('d'), array('i', [1]) < array('i', [1, 0]), array('b', [1, 2]) > array('B', [1]))\nprint(a == [3, 7, n], a != (3,))\ntry:\n    print(a < [1])\nexcept TypeError as error:\n    print(str(error))\n"),
)


POP_INDEX = """from array import array
row = array('b', [1, 2, 3])
alias = row
mode = int(input())
indices = [None, False, -1, 12]
index = indices[mode] if mode < len(indices) else int(input())
try:
    print(row.pop(index))
except (TypeError, IndexError, OverflowError) as error:
    print(str(error))
print(alias)
empty = array('b')
try:
    empty.pop(index)
except (TypeError, IndexError, OverflowError) as error:
    print(str(error))
"""


class ArrayBufferMethods(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        pop_cases = tuple(
            (integer, stdin, POP_INDEX)
            for integer, stdin in (
                ('i64', '0\n'), ('i64', '2\n'), ('bigint', '1\n'),
                ('bigint', '3\n'), ('bigint', '4\n18446744073709551616\n'),
            )
        )
        for index, (integer, stdin, source) in enumerate(CASES + pop_cases):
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
