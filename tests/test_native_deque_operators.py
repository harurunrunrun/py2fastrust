"""deque concatenation keeps the left maxlen; deque * n and in-place *= follow deque_inplace_repeat."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from collections import deque\nprint(list(deque([1],maxlen=2)+deque([2])), (deque([1],maxlen=2)+deque([2])).maxlen)\nq=deque([1,2],maxlen=3)\na=q\nq*=2\nprint(list(a),a is q)\n'),
    ('i64', '3\n', "from collections import deque\nn = int(input())\nq = deque([1, 2, 3], maxlen=4)\nprint(q * 3, deque([1, 2], maxlen=5) * 0, deque([1], maxlen=2) + deque([5, 6, 7]), deque([n]) * n)\nr = deque(range(n))\nalias = r\nr *= n\nprint(r, alias is r, len(r))\nr *= 0\nprint(r, alias)\ns = deque([4, 5], maxlen=3)\ns *= 10 ** 6\nprint(s)\nboth = deque([n]) + deque(['x'])\nprint(both)\n"),
    ('bigint', '4\n', "from collections import deque\nn = int(input())\nq = deque([1, 2, 3], maxlen=4)\nprint(q * 3, deque([1, 2], maxlen=5) * 0, deque([1], maxlen=2) + deque([5, 6, 7]), deque([n]) * n)\nr = deque(range(n))\nalias = r\nr *= n\nprint(r, alias is r, len(r))\nr *= 0\nprint(r, alias)\ns = deque([4, 5], maxlen=3)\ns *= 10 ** 6\nprint(s)\nt = deque([1, 2])\ntry:\n    t *= 10 ** 30\nexcept OverflowError as error:\n    print(str(error))\nboth = deque([n]) + deque(['x'])\nprint(both)\n"),
)


class DequeOperators(unittest.TestCase):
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
