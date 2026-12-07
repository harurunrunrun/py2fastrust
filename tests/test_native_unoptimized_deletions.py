"""List deletions build with and without runtime pruning (--no-optimize --no-compact)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAMS = (
    'values = [1, 2]\ndel values[0]\nprint(values)\n',
    'values = [1, 2, 3, 4]\ndel values[0]\nprint(values)\ndel values[::2]\nprint(values)\n',
    'def f(items):\n    del items[-1]\n    return items\nprint(f([3, 4, 5]))\n',
    # Deletion from a fresh function-local list inside loops.
    'def choose(weights):\n    values = []\n    for value in weights:\n        values.append(value)\n        if len(values) > 1:\n            del values[0]\n    return values\n\nprint(choose([1, 2]))\ndef trim(n):\n    items = [i * i for i in range(n)]\n    while len(items) > 2:\n        del items[-1]\n        del items[0]\n    return items\nprint(trim(7), trim(2))\n',
)


class UnoptimizedDeletions(unittest.TestCase):
    def test_programs(self):
        for program in PROGRAMS:
          for optimize in (False, True):
            with self.subTest(program=program, optimize=optimize):
                result = transpile(program, TranspileOptions(license='none', arithmetic='python', optimize=optimize, compact=optimize))
                self.assertTrue(result.success, result.diagnostics)
                expected = subprocess.run([sys.executable, '-c', program], capture_output=True, text=True, timeout=60)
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
