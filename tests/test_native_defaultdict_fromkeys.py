"""collections.defaultdict.fromkeys: the inherited classmethod builds a defaultdict with a None default_factory."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '4\n', 'from collections import defaultdict\n\nsector = int(input())\nshared = [2]\nroster = defaultdict.fromkeys([sector, sector + 1], shared)\n'
                   'roster[sector].append(3)\nprint(roster[sector + 1], roster.default_factory is None)\n'),
    ('bigint', '4\n', 'from collections import defaultdict\n\nsector = int(input())\nshared = [2]\nroster = defaultdict.fromkeys([sector, sector + 1], shared)\n'
                      'roster[sector].append(3)\nprint(roster[sector + 1], roster.default_factory is None)\n'),
    ('i64', '', 'import collections\nd=collections.defaultdict.fromkeys("abca")\nprint(d, len(d), list(d))\n'
                'try:\n    d["z"]\nexcept KeyError as error:\n    print("KeyError", error)\nprint(d)\n'),
    ('i64', '', 'from collections import defaultdict\nd=defaultdict.fromkeys(range(3),0)\nd.default_factory=int\nd[5]+=2\nprint(d, sorted(d.items()))\n'),
)


class DefaultdictFromkeys(unittest.TestCase):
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
