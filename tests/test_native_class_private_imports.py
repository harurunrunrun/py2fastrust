"""from-imports inside a class body or method mangle private member names (IMPORT_FROM)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


HELPER = '__weight = 1\n_Ranker__weight = 2\n'

PROGRAMS = ('class Ranker:\n    def score(self):\n        from rates import __weight as value\n        return value\n    def other(self):\n        from rates import __weight\n        return __weight\nfrom rates import __weight\nprint(Ranker().score(), Ranker().other(), __weight)\n',)


class ClassPrivateImports(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_programs(self):
        for index, source in enumerate(PROGRAMS):
            with self.subTest(index=index), tempfile.TemporaryDirectory(prefix='pytors-linked-cache-') as directory:
                root = Path(directory)
                (root / 'rates.py').write_text(HELPER)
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
