"""Counters built from generator expressions support subtract and ordered views."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'from collections import Counter\n\ndef solve(values):\n    a = Counter(x % 3 for x in values)\n    b = Counter(x % 3 for x in reversed(values))\n    a.subtract(b)\n    print(list(a.values()))\n    c = Counter(v * v for v in values if v > 1)\n    c.subtract(Counter(v for v in [4, 4, 9]))\n    print(sorted(c.items()))\n    for key, value in c.items():\n        print(key, value)\n\nsolve([1, 2, 3])\n'


class GeneratorCounters(unittest.TestCase):
    def test_i64(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
