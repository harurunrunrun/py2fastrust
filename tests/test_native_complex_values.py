"""complex() construction and complex real/imag/conjugate match CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'print(complex(1,2))\nprint(pow(2,complex(0,1)))\nprint(2**complex(0,1), complex(3,-4)**2)\nprint(complex(2, 3))\nprint((2j).real, (2j).imag)\nz = complex(1.5, -2)\nprint(z, z.real, z.imag, z.conjugate(), complex(), complex(4), complex(True, 0.5), complex(z))\nw = z + 1\nprint(w.real + w.imag, complex(int(input()), 7))\n'


class ComplexValues(unittest.TestCase):
    def test_i64(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input='5\n', capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input='5\n', capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
