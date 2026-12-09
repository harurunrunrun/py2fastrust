"""break/continue/return that stay inside a finally body (nested loops and definitions) are not finally exits."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'def route():\n    try:\n        return 9\n    finally:\n        for step in range(3):\n            print(step)\n            break\nprint(route())\n'),
    ('bigint', '', 'def route():\n    try:\n        return 9\n    finally:\n        for step in range(3):\n            if step == 1:\n                continue\n            print(step)\nprint(route())\n'),
    ('i64', '', 'def route():\n    try:\n        return 9\n    finally:\n        def cleanup():\n            return 2\n        print(cleanup())\nprint(route())\n'),
)


class FinallyInnerControl(unittest.TestCase):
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


class FinallyExitGuard(unittest.TestCase):
    def test_break_leaving_finally_stays_positioned(self):
        result = transpile('def f():\n    for i in range(3):\n        try:\n            pass\n        finally:\n            break\n    return 1\nprint(f())\n', TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 6)


if __name__ == '__main__':
    unittest.main()
