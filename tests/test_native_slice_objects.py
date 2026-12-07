"""slice objects index sequences like slice syntax and expose their bounds."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'window = slice(0, 3, 2)\nprint([1, 2, 3][window])\ntail = slice(1, None)\nprint([1, 2, 3][tail], \'abcd\'[tail], (5, 6, 7)[tail], b\'xyz\'[tail], window, tail)\nn = int(input())\nrev = slice(None, None, -n)\nprint(list(range(10))[rev], rev.start, rev.stop, rev.step, slice(n))\nprint("abcdef"[slice(n, -1)], bool(window))\n'


class SliceObjects(unittest.TestCase):
    def test_i64(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            for data in ('2\n', '1\n', '-1\n'):
                expected = subprocess.run([sys.executable, '-c', PROGRAM], input=data, capture_output=True, text=True, timeout=60)
                actual = subprocess.run([str(directory / 'main')], input=data, capture_output=True, text=True, timeout=60)
                self.assertEqual(actual.stdout, expected.stdout, data)
        finally:
            shutil.rmtree(directory)


if __name__ == '__main__':
    unittest.main()
