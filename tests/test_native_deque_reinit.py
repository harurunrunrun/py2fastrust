"""deque.__init__ on an existing deque resets maxlen, clears and extends it in place."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from collections import deque\n\nqueue = deque([1, 2], maxlen=3)\nalias = queue\nqueue.__init__([4, 5, 6], maxlen=2)\nprint(alias, alias.maxlen)\n'),
    ('i64', '3\n', 'from collections import deque\nn = int(input())\nq = deque(range(n))\nq.__init__()\nprint(q, q.maxlen)\nq.__init__(range(n, n + 4), n)\nprint(q, q.maxlen)\nq.__init__(maxlen=None, iterable=[7])\nq.append(8)\nprint(q, q.maxlen)\ntry:\n    q.__init__([1], -1)\nexcept ValueError as error:\n    print(str(error))\n'),
    ('bigint', '2\n', 'from collections import deque\nn = int(input())\nq = deque(range(n))\nq.__init__()\nprint(q, q.maxlen)\nq.__init__(range(n, n + 4), n)\nprint(q, q.maxlen)\nq.__init__(maxlen=None, iterable=[7])\nq.append(8)\nprint(q, q.maxlen)\ntry:\n    q.__init__([1], -1)\nexcept ValueError as error:\n    print(str(error))\n'),
)


class DequeReinit(unittest.TestCase):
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
