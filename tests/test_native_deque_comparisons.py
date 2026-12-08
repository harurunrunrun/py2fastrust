"""deque rich comparisons follow deque_richcompare."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3\n', 'from collections import deque\nn=int(input())\nleft=deque([n])\nright=deque([7])\ntry:\n    print(left == right)\nexcept ValueError:\n    print("invalid")\n'),
    ('i64', '7\n', 'from collections import deque\nn=int(input())\nleft=deque([n])\nright=deque([7])\nclass Compare:\n    def run(self,a,b):return a == b\nprint(Compare().run(left,right))\n'),
    ('i64', '3\n', "from collections import deque\nn = int(input())\na = deque([1, 2, n])\nb = deque([1, 2, 3], maxlen=5)\nc = deque([1, 2])\nprint(a == b, a != b, c < a, a <= b, a > c, b >= a, deque() == deque(), a == [1, 2, n], deque([1.5]) == deque([1.5]))\nwords = deque(['x', 'y'])\nprint(words < deque(['x', 'z']), words == deque(['x', 'y']))\n"),
    ('bigint', '4\n', "from collections import deque\nn = int(input())\na = deque([1, 2, n])\nb = deque([1, 2, 3], maxlen=5)\nc = deque([1, 2])\nprint(a == b, a != b, c < a, a <= b, a > c, b >= a, deque() == deque(), a == [1, 2, n], deque([1.5]) == deque([1.5]))\nwords = deque(['x', 'y'])\nprint(words < deque(['x', 'z']), words == deque(['x', 'y']))\n"),
)


class DequeComparisons(unittest.TestCase):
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
