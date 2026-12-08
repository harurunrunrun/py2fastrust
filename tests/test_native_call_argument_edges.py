"""Lent call temporaries, nullable print separators and stdout.write(None) diagnostics."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('', 'def score(cache: list[int]) -> int:\n    cache[0] += 1\n    return cache[0]\n\nprint(score([4]))\n'),
    ('2\n', 'def score(cache: list[int]) -> int:\n    cache[0] += 1\n    return cache[0]\n\n'
            'print(score([4] * int(input())))\nprint(score([4]))\n'),
    ('0\n', 'sep = None if int(input()) else ":"\nprint(*[7, 9], sep=sep)\n'),
    ('1\n', 'sep = None if int(input()) else ":"\nprint(*[7, 9], sep=sep)\n'),
    ('', 'import sys\ntry:\n    sys.stdout.write(None)\nexcept TypeError as error:\n    print(str(error))\n'),
)


class CallArgumentEdges(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer='i64'))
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
