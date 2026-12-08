"""Optional deque maxlen in loops, bytes.replace buffers, array += typecode errors, repeat repr."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('bigint', '', 'from collections import deque\nfor n in range(-1,2):\n    k=n if n>=0 else None\n    q=deque([1],maxlen=k)\n    print(list(q))\n'),
    ('i64', '', 'from collections import deque\nfor n in range(-1,2):\n    k=n if n>=0 else None\n    q=deque([1],maxlen=k)\n    print(list(q))\n'),
    ('i64', '', "from array import array\nprint(b'AB'.replace(bytearray(b'A'), b'X'))\nprint(b'AB'.replace(b'A', bytearray(b'X')))\nprint(b'AB'.replace(array('B',[65]), b'X'))\nprint(b'ABAB'.replace(bytearray(b'B'), array('B', [67, 68]), 1))\n"),
    ('i64', '', "from array import array\nleft=array('b',[1])\ntry:\n    left+=array('h',[2])\nexcept TypeError as e:\n    print(str(e))\nprint(list(left))\ntry:\n    print(left+array('h',[2]))\nexcept TypeError as e:\n    print(str(e))\n"),
    ('i64', '', "from itertools import repeat\nactive=repeat(7,3)\nprint(repr(active)=='repeat(7, 3)')\nnext(active)\nprint(repr(active)=='repeat(7, 2)')\n"),
    ('i64', '', "from itertools import repeat\nitem=[7]\nactive=repeat(item,3)\nnext(active).append(8)\nprint(str(active)=='repeat([7, 8], 2)')\n"),
    ('i64', '', "from itertools import repeat\nprint(repr(repeat(7))=='repeat(7)')\n"),
    ('i64', '2\n', 'from itertools import repeat\nn = int(input())\nr = repeat("ab", n)\nprint(repr(r), str(repeat(1.5)), [repeat((1, 2), 0)])\nnext(r)\nprint(r)\n'),
)


class Containers401(unittest.TestCase):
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
