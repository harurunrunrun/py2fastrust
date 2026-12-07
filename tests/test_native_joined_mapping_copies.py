"""set.copy()/dict.copy() of same-layout values from several allocation sites."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

CASES = [('3\n', 's={1}\nfor _ in range(int(input())):\n    s=s.copy()\n    s.add(len(s)*5)\nprint(s)\nd={1:2}\nfor _ in range(2):\n    d=d.copy()\n    d[len(d)]=0\nprint(d)\n'), ('1\n', 's={1}\nfor _ in range(int(input())):\n    s=s.copy()\nprint(s)\n'), ('', 'def counted(c):\n    return len(c.copy())\nprint(counted({1}), counted({2}))\n'), ('', 'def count(values):\n    return len(values.copy())\nprint(count({1: 2}), count({3: 4}))\n')]


class JoinedMappingCopies(unittest.TestCase):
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
