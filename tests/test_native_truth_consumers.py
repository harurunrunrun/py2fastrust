"""all, any and filter calling a source __bool__ for each truth test."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "class Candidate:\n    def __init__(self, ok):\n        self.ok = ok\n    def __bool__(self):\n        print('bool', self.ok)\n        return self.ok\n\nprint(all([Candidate(True)]))\nprint(any([Candidate(False), Candidate(True), Candidate(True)]))\nprint(all(Candidate(v) for v in (True, False, True)))\n"),
    ('bigint', '', "class Candidate:\n    def __init__(self, ok):\n        self.ok = ok\n    def __bool__(self):\n        print('bool', self.ok)\n        return self.ok\n\nkept = list(filter(None, [Candidate(True), Candidate(False)]))\nprint(len(kept))\npicked = list(filter(lambda value: Candidate(value > 1), [1, 2, 3]))\nprint(picked)\n"),
    ('i64', '', 'class Candidate:\n    def __init__(self, ok):\n        self.ok = ok\n    def __bool__(self):\n        print(\'bool\', self.ok)\n        return self.ok\n\nfor value in filter(None, [Candidate(False), Candidate(True)]):\n    print("kept", value.ok)\n'),
)


class TruthConsumers(unittest.TestCase):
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
