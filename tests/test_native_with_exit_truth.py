"""A with statement whose __exit__ result is a source object tested through __bool__ or __len__."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "class Approval:\n    def __bool__(self):\n        print('decide')\n        return True\n\nclass Trial:\n    def __enter__(self):\n        return 1\n"
                "    def __exit__(self, kind, value, trace):\n        return Approval()\n\nwith Trial() as score:\n    print(score)\n\n"
                "with Trial():\n    raise ValueError('rejected')\nprint('continue')\n"),
    ('bigint', '', "class Verdict:\n    def __init__(self, items):\n        self.items = items\n    def __len__(self):\n        print('len', len(self.items))\n        return len(self.items)\n\n"
                   "class Trial:\n    def __init__(self, items):\n        self.items = items\n    def __enter__(self):\n        return self\n"
                   "    def __exit__(self, kind, value, trace):\n        return Verdict(self.items)\n\n"
                   "with Trial([1]):\n    raise ValueError('kept')\nprint('suppressed')\n"
                   "try:\n    with Trial([]):\n        raise ValueError('raised')\nexcept ValueError as error:\n    print('caught', error)\n"),
)


class WithExitTruth(unittest.TestCase):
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
