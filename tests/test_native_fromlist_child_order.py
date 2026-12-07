"""Grouped from-imports load missing child modules before binding any name (_handle_fromlist)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ({'pkg/__init__.py': 'score = 1\n', 'pkg/tune.py': 'import pkg\npkg.score = 2\n'},
     'from pkg import score, tune\nprint(score)\n'),
    ({'pkg/__init__.py': 'score = 1\n', 'pkg/tune.py': "raise ValueError('tuning unavailable')\n"},
     "try:\n    from pkg import score, tune\nexcept ValueError:\n    print('score' in globals())\n"),
)


class FromlistChildOrder(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (files, source) in enumerate(CASES):
            with self.subTest(index=index), tempfile.TemporaryDirectory(prefix='pytors-fromlist-') as directory:
                root = Path(directory)
                for name, text in files.items():
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).write_text(text)
                script = root / 'main.py'
                script.write_text(source)
                expected = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=60, cwd=root)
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
