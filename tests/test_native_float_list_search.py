"""list.count/index/remove over floats use identity-first equality on class frames."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'r = [1.0, 2.0]\nprint(r.count(1.0),r.index(1.0))\n'),
    ('i64', '', 'r = [1.0, 2.0]\nr.remove(1.0)\nprint(r)\n'),
    ('i64', '2.5\n', 'n = float(input())\nnan = float("nan")\nr = [1.0, n, nan, 2.0, n]\nprint(r.count(n), r.index(n), r.count(nan), r.index(nan), r.count(1))\nr.remove(n)\nprint(r)\n'),
)


class FloatListSearch(unittest.TestCase):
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
