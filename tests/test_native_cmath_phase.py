"""cmath.phase over int, float and complex values, including c_atan2 special values."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from cmath import phase\n\nprint(phase(1j))\n'),
    ('bigint', '3\n', "from cmath import phase\nimport math\n\nprint(phase(1j))\nn = int(input())\nvalues = [complex(n, -1), complex(-n, 0.0), complex(-1, -0.0), complex(math.inf, -math.inf), complex(math.nan, 1)]\nprint([phase(v) for v in values], phase(-n), phase(-0.0), phase(True), phase(2.5))\ntry:\n    phase('x')\nexcept TypeError as error:\n    print(error)\n"),
    ('i64', '', 'from cmath import phase\nimport math\nvals=[0.0,-0.0,1.0,-1.0,math.inf,-math.inf,math.nan,1e-300,-5e300]\nprint([phase(complex(a,b)) for a in vals for b in vals])\n'),
)


class CmathPhase(unittest.TestCase):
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
