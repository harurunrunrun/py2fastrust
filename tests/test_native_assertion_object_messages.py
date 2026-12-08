"""Assertion messages that are source instances are shown with their __str__/__repr__."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "class Message:\n    def __str__(self): return 'route is full'\ntry: assert False, Message()\nexcept AssertionError as error: print(str(error))\n"),
    ('i64', '3\n', "class Plain:\n    pass\nclass Shown:\n    def __init__(self, n): self.n = n\n    def __repr__(self): return f'Shown({self.n})'\nn = int(input())\nfor message in [Shown(n), Shown(n + 1)]:\n    try:\n        assert n < 0, message\n    except AssertionError as error:\n        print(str(error))\ntry:\n    assert n > 100, Plain()\nexcept AssertionError as error:\n    print(str(error).startswith('<__main__.Plain object at 0x'))\n"),
    ('bigint', '4\n', "class Plain:\n    pass\nclass Shown:\n    def __init__(self, n): self.n = n\n    def __repr__(self): return f'Shown({self.n})'\nn = int(input())\nfor message in [Shown(n), Shown(n + 1)]:\n    try:\n        assert n < 0, message\n    except AssertionError as error:\n        print(str(error))\ntry:\n    assert n > 100, Plain()\nexcept AssertionError as error:\n    print(str(error).startswith('<__main__.Plain object at 0x'))\n"),
)


class AssertionObjectMessages(unittest.TestCase):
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
