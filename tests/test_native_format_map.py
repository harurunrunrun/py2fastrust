"""Literal str.format_map templates over dict and Counter mappings."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '7\n', "score = int(input())\nprint('gain={score:04d}'.format_map({'score': score}))\n"),
    ('i64', '7\n', "from collections import defaultdict\nn = int(input())\nfields = {'name': 'route', 'score': n}\nprint('{name!r:>9}|{score:+x}|{name}'.format_map(fields))\ntry:\n    print('{name} {missing}'.format_map(fields))\nexcept KeyError as error:\n    print('key', str(error))\ntry:\n    print('{name} {}'.format_map(fields))\nexcept ValueError as error:\n    print('value', str(error))\nfrom collections import Counter\ntally = Counter({'a': n})\nprint('{a}-{b}'.format_map(tally), tally)\n"),
    ('bigint', '3\n', "from collections import defaultdict\nn = int(input())\nfields = {'name': 'route', 'score': n}\nprint('{name!r:>9}|{score:+x}|{name}'.format_map(fields))\ntry:\n    print('{name} {missing}'.format_map(fields))\nexcept KeyError as error:\n    print('key', str(error))\ntry:\n    print('{name} {}'.format_map(fields))\nexcept ValueError as error:\n    print('value', str(error))\nfrom collections import Counter\ntally = Counter({'a': n})\nprint('{a}-{b}'.format_map(tally), tally)\n"),
)


class FormatMap(unittest.TestCase):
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
