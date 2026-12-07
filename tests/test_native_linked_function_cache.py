"""functools.cache on a top-level function of an imported source module."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


HELPER = '''from functools import cache
calls = [0]
@cache
def score(x):
    calls[0] += 1
    return x + 1
def twice(x):
    return score(x) + score(x)
'''

PROGRAMS = (
    'from metric import score\nprint(score(3))\n',
    'from metric import score, twice, calls\nimport metric\nprint(score(3), score(3), twice(3), metric.score(4), calls[0])\n',
    'import metric\nf = metric.score\nprint(f(1), f(1), metric.calls[0])\n',
)


class LinkedFunctionCache(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_programs(self):
        for index, source in enumerate(PROGRAMS):
            with self.subTest(index=index), tempfile.TemporaryDirectory(prefix='pytors-linked-cache-') as directory:
                root = Path(directory)
                (root / 'metric.py').write_text(HELPER)
                script = root / 'main.py'
                script.write_text(source)
                expected = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(filename=str(script), module_paths=(root,), integer='i64', license='none'))
                self.assertTrue(result.success, result.diagnostics)
                (root / 'main.rs').write_text(result.rust_source)
                built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=root,
                                       capture_output=True, text=True, timeout=600)
                self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                actual = subprocess.run([str(root / 'main')], capture_output=True, text=True, timeout=60)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
