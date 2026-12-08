"""bytes(obj) calls a source __bytes__ method and checks its result type."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "class Score:\n    def __bytes__(self):\n        return b'R'\n\nprint(bytes(Score()))\n"),
    ('i64', '3\n', "class Tag:\n    def __init__(self, n):\n        self.n = n\n    def __bytes__(self):\n        return bytes([65 + self.n]) * self.n\nclass Wrong:\n    def __bytes__(self):\n        return 'text'\nn = int(input())\nprint(bytes(Tag(n)), bytes(Tag(1)) + b'!')\ntry:\n    print(bytes(Wrong()))\nexcept TypeError as error:\n    print(str(error))\n"),
    ('bigint', '2\n', "class Tag:\n    def __init__(self, n):\n        self.n = n\n    def __bytes__(self):\n        return bytes([65 + self.n]) * self.n\nclass Wrong:\n    def __bytes__(self):\n        return 'text'\nn = int(input())\nprint(bytes(Tag(n)), bytes(Tag(1)) + b'!')\ntry:\n    print(bytes(Wrong()))\nexcept TypeError as error:\n    print(str(error))\n"),
)


class BytesSlot(unittest.TestCase):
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
