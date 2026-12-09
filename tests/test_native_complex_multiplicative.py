"""complex multiplication and division (_Py_c_prod, _Py_c_quot) with 3.14 mixed-mode real operands."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'point=1+2j\nprint(point*1j)\n'),
    ('bigint', '', 'point=1+2j\nprint(point/(1j),1j/point)\nz=point\nz*=2\nz/=1j\nprint(z)\n'),
    ('i64', '3\n', "import math\nvals = [0.0, -0.0, -2.5, 3e300, math.inf, -math.inf, math.nan]\ncs = [complex(a, b) for a in vals for b in vals]\nrs = vals\ndef show(z):\n    return repr(z)\nout = []\nfor z in cs:\n    for w in cs:\n        out.append(show(z * w))\n        try:\n            out.append(show(z / w))\n        except ZeroDivisionError as error:\n            out.append('Z')\n    for r in rs:\n        out.append(show(z * r)); out.append(show(r * z))\n        try:\n            out.append(show(z / r))\n        except ZeroDivisionError:\n            out.append('Z')\n        try:\n            out.append(show(r / z))\n        except ZeroDivisionError:\n            out.append('Z')\nn = int(input())\nout.append(show((1+2j) * n)); out.append(show(n / (1+2j)))\nprint(len(out))\nimport sys\nsys.stdout.write('\\n'.join(out) + '\\n')\n"),
    ('bigint', '', 'try:\n    print(1j/0)\nexcept ZeroDivisionError as error:\n    print(error)\ntry:\n    print(2/0j)\nexcept ZeroDivisionError as error:\n    print(error)\nprint((1+1j)*10**20, 10**20/(1+1j))\n'),
)


class ComplexMultiplicative(unittest.TestCase):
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
