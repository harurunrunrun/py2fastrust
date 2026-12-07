"""Bundled ACL SCCGraph/TwoSAT without edges build (typed unreachable positional projections)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

# (source, stdin, expected stdout or None to ask CPython; atcoder imports are not installed for CPython)
CASES = [('from atcoder.scc import SCCGraph\nprint(SCCGraph(1).scc())\n', '', '[[0]]\n'), ('from atcoder.twosat import TwoSAT\nstate=TwoSAT(2)\nprint(state.satisfiable(),state.answer())\n', '', 'True [False, False]\n')]


class AclEmptyGraphs(unittest.TestCase):
    def test_cases(self):
        for index, (source, stdin, expected) in enumerate(CASES):
            with self.subTest(index=index):
                if expected is None:
                    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60).stdout
                result = transpile(source, TranspileOptions(license='none', integer='i64', arithmetic='python'))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory, capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    self.assertNotIn('warning', built.stderr, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected)


if __name__ == '__main__':
    unittest.main()
