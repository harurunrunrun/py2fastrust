"""A module that defines __getattr__ still exports its unconditionally bound names directly."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

SCORING = 'threshold=12\ndef __getattr__(name):\n    return 99\n'
CASES = (
    ('i64', {'solver.py': 'import scoring\nprint(scoring.threshold)\n', 'scoring.py': SCORING}),
    ('bigint', {'solver.py': 'from scoring import threshold\nprint(threshold)\n', 'scoring.py': SCORING}),
)


class ModuleGetattrExports(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, files) in enumerate(CASES):
            with self.subTest(index=index):
                directory = Path(tempfile.mkdtemp())
                try:
                    for name, text in files.items():
                        (directory / name).write_text(text)
                    main = directory / 'solver.py'
                    expected = subprocess.run([sys.executable, str(main)], capture_output=True, text=True, timeout=60, cwd=directory)
                    result = transpile(main.read_text(), TranspileOptions(license='none', integer=integer, filename=str(main)))
                    self.assertTrue(result.success, result.diagnostics)
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)

    def test_missing_names_still_need_the_fallback(self):
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'scoring.py').write_text(SCORING)
            main = directory / 'solver.py'
            main.write_text('import scoring\nprint(scoring.other)\n')
            result = transpile(main.read_text(), TranspileOptions(license='none', filename=str(main)))
        finally:
            shutil.rmtree(directory)
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].code, 'E006')


if __name__ == '__main__':
    unittest.main()
