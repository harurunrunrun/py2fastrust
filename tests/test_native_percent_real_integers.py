"""printf-style real directives (%e/%f/%g) convert int and bool operands like float()."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '7\n', "score = int(input())\nx = score + 1\nprint('%.3f' % x)\n"),
    ('i64', '7\n', "def main():\n    score = int(input())\n    print('%.3e' % score)\nmain()\n"),
    ('bigint', '7\n', "score = int(input())\nprint('%.3e' % score)\nprint('%e %E %f %g %G %F %.2f %+08.3f %-9.1e|' % (score, score, score, score, score, score, True, -score, score * 10**6))\nflag = score > 3\nprint('%.1f %g' % (flag, False))\nbig = int('9' * (score * 50))\ntry:\n    print('%e' % big)\nexcept OverflowError as error:\n    print('overflow', str(error))\n"),
    ('bigint', '2\n', "score = int(input())\nprint('%.3e' % score)\nprint('%e %E %f %g %G %F %.2f %+08.3f %-9.1e|' % (score, score, score, score, score, score, True, -score, score * 10**6))\nflag = score > 3\nprint('%.1f %g' % (flag, False))\nbig = int('9' * (score * 50))\ntry:\n    print('%e' % big)\nexcept OverflowError as error:\n    print('overflow', str(error))\n"),
)


class PercentRealIntegers(unittest.TestCase):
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
