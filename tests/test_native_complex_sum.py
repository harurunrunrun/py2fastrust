"""sum() over complex items and starts: the compensated complex phase of builtin_sum_impl and 3.14 mixed-mode addition."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3\n', 'print(sum([1j, 2j]))\nprint(sum([1j, 2j], start=1+0j))\nprint(sum([0.1j]*10), sum([1, 0.5j]), sum([0.5, 1j, 2]), sum([1e100j, 1j, -1e100j]))\nn = int(input())\nprint(sum([complex(n, -0.0)]), sum([2, complex(0, -0.0)]))\nvalues = [complex(i, n) for i in range(n)]\nprint(sum(values), sum(complex(0, x) for x in range(n)))\nprint(sum([complex(1, -0.0), 1]), sum([0.5, complex(1, -0.0)]), sum([1.5, 2], start=complex(0, -0.0)))\n'),
    ('bigint', '4\n', 'print(sum([1j, 2j]))\nprint(sum([1j, 2j], start=1+0j))\nprint(sum([0.1j]*10), sum([1, 0.5j]), sum([0.5, 1j, 2]), sum([1e100j, 1j, -1e100j]))\nn = int(input())\nprint(sum([complex(n, -0.0)]), sum([2, complex(0, -0.0)]))\nvalues = [complex(i, n) for i in range(n)]\nprint(sum(values), sum(complex(0, x) for x in range(n)))\nprint(sum([complex(1, -0.0), 1]), sum([0.5, complex(1, -0.0)]), sum([1.5, 2], start=complex(0, -0.0)))\n'),
    ('bigint', '', 'print(sum([1j, 10**30, 2]), sum([0.5, 10**30, 1j]), sum([10**30, 1j, 3]))\n'),
)


class ComplexSum(unittest.TestCase):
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
