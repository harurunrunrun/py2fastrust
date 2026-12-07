"""operator.is_none and operator.is_not_none as calls and callbacks."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'from operator import is_not_none, is_none\nprint(list(filter(is_not_none, [None, 2])))\nprint(is_none(None), is_none(0), is_not_none(None))\nvalues = [3, None, 5, None]\nprint(sum(1 for v in values if is_none(v)), [v for v in values if is_not_none(v)])\n'


class OperatorNoneTests(unittest.TestCase):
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
