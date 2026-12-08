"""islice next-index overflow follows islice_next; class bodies calling their own functions."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from itertools import islice\nprint(list(islice([0, 1, 2], 1, None, 9223372036854775807)))\n'),
    ('i64', '3\n', 'from itertools import islice\nn = int(input())\ndata = list(range(20))\nprint(list(islice(data, 1, None, n)), list(islice(data, 2, 15, 4)), list(islice(data, 5)), list(islice(data, 3, None)), list(islice(iter(data), 0, 7, 3)))\nprint(list(islice(data, 1, 30, 9223372036854775807)), list(islice(range(10), 2, None, 9223372036854775806)))\n'),
    ('bigint', '7\n', 'from itertools import islice\nn = int(input())\ndata = list(range(20))\nprint(list(islice(data, 1, None, n)), list(islice(data, 2, 15, 4)), list(islice(data, 5)), list(islice(data, 3, None)), list(islice(iter(data), 0, 7, 3)))\nprint(list(islice(data, 1, 30, 9223372036854775807)), list(islice(range(10), 2, None, 9223372036854775806)))\n'),
    ('i64', '', 'class Policy:\n    def score(x):\n        return x+1\n    mark=score(3)\n\nprint(Policy.mark)\n'),
)


class IsliceOverflow(unittest.TestCase):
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
