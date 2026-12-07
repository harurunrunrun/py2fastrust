"""open(0).read(size) and readline(size) count decoded characters and keep the rest pending."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

CASES = [('ab\r\ncdefg\nhij\nkel\nmno\npqr', 'f = open(0)\nprint(repr(f.read(2)), repr(f.readline(3)), repr(f.readline()), repr(f.read(0)), repr(f.readline(-1)), repr(f.read(5)), repr(f.read(None)), repr(f.read(4)))\n')]


class OpenStdinSizes(unittest.TestCase):
    def test_cases(self):
        for index, (stdin, source) in enumerate(CASES):
            for integer in ('i64', 'i128', 'bigint'):
                with self.subTest(index=index, integer=integer):
                    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                    result = transpile(source, TranspileOptions(license='none', integer=integer))
                    self.assertTrue(result.success, result.diagnostics)
                    directory = Path(tempfile.mkdtemp())
                    try:
                        (directory / 'main.rs').write_text(result.rust_source)
                        built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory, capture_output=True, text=True, timeout=600)
                        self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                        actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                    finally:
                        shutil.rmtree(directory)
                    self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
