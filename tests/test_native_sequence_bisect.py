"""bisect searches over tuples, bytes and ASCII str."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from bisect import bisect_left\nprint(bisect_left((1, 3, 5), 4))\n'),
    ('i64', '', 'from bisect import bisect_right\nprint(bisect_right("AABC", "A"))\n'),
    ('i64', '', 'from bisect import bisect_right\nprint(bisect_right(b"AABC", 65))\n'),
    ('i64', '3\n', "from bisect import bisect_left, bisect_right\nimport bisect\nn = int(input())\nmarks = tuple(range(0, 10 * n, 3))\nwords = ('apple', 'kiwi', 'pear')\nprint(bisect_left(marks, 7), bisect_right(marks, 9), bisect.bisect(marks, n), bisect_left(marks, 4, 2), bisect_right(marks, 100, 0, 3))\nprint(bisect_left(words, 'banana'), bisect_right('aabcc', 'b'), bisect_left(b'\\x01\\x05\\x09', 6), bisect_left((1.5, 2.5), n))\n"),
    ('bigint', '5\n', "from bisect import bisect_left, bisect_right\nimport bisect\nn = int(input())\nmarks = tuple(range(0, 10 * n, 3))\nwords = ('apple', 'kiwi', 'pear')\nprint(bisect_left(marks, 7), bisect_right(marks, 9), bisect.bisect(marks, n), bisect_left(marks, 4, 2), bisect_right(marks, 100, 0, 3))\nprint(bisect_left(words, 'banana'), bisect_right('aabcc', 'b'), bisect_left(b'\\x01\\x05\\x09', 6), bisect_left((1.5, 2.5), n))\n"),
)


class SequenceBisect(unittest.TestCase):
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
