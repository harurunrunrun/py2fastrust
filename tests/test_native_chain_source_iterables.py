"""itertools.chain acquires source-defined iterables lazily at their chain() iteration site."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from itertools import chain\nclass Route:\n    def __iter__(self):return iter([3,7])\ncursor=chain(Route())\nprint(next(cursor),list(cursor))\n'),
    ('i64', '3\n', 'from itertools import chain\nclass Route:\n    def __init__(self, n):\n        self.n = n\n    def __iter__(self):\n        return iter(range(self.n))\nclass Steps:\n    def __iter__(self):\n        return self\n    def __init__(self):\n        self.k = 0\n    def __next__(self):\n        self.k += 1\n        if self.k > 2:\n            raise StopIteration\n        return self.k * 10\nn = int(input())\nprint(list(chain(Route(n), [99], Route(2))), list(chain(Steps(), Route(1))))\nc = chain(Route(n), Steps())\nprint(next(c), list(c))\n'),
    ('bigint', '2\n', 'from itertools import chain\nclass Route:\n    def __init__(self, n):\n        self.n = n\n    def __iter__(self):\n        return iter(range(self.n))\nclass Steps:\n    def __iter__(self):\n        return self\n    def __init__(self):\n        self.k = 0\n    def __next__(self):\n        self.k += 1\n        if self.k > 2:\n            raise StopIteration\n        return self.k * 10\nn = int(input())\nprint(list(chain(Route(n), [99], Route(2))), list(chain(Steps(), Route(1))))\nc = chain(Route(n), Steps())\nprint(next(c), list(c))\n'),
)


class ChainSourceIterables(unittest.TestCase):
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
