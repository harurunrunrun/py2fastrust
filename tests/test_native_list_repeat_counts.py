"""List repetition converts its count with PyNumber_AsSsize_t before clamping negatives."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('bigint', '', 'try:\n    print([1] * -9223372036854775809)\nexcept OverflowError as e:\n    print(str(e))\n'),
    ('i128', '', 'try:\n    print([1] * -9223372036854775809)\nexcept OverflowError as e:\n    print(str(e))\n'),
    ('bigint', '-9223372036854775809\n', 'a = [1]\nn = int(input())\ntry:\n    a *= n\nexcept OverflowError as e:\n    print(str(e))\nprint(a)\n'),
    ('bigint', '-3\n', 'a = [1]\nn = int(input())\ntry:\n    a *= n\nexcept OverflowError as e:\n    print(str(e))\nprint(a)\n'),
)


class ListRepeatCounts(unittest.TestCase):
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
