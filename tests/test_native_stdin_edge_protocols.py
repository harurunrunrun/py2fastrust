"""Standard-input readers: readline size overflow text, oversized binary reads and stream aliases."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('bigint', '', 'import sys\ntry:\n    print(sys.stdin.readline(1 << 100))\nexcept OverflowError as error:\n    print(str(error))\n'
                   'try:\n    print(sys.stdin.read(1 << 100))\nexcept OverflowError as error:\n    print(str(error))\n'),
    ('i128', '', 'import sys\ntry:\n    print(sys.stdin.readline(-(1 << 100)))\nexcept OverflowError as error:\n    print(str(error))\n'),
    ('i64', 'x\n', 'import sys\n\ntry:\n    print(sys.stdin.buffer.read(1 << 62))\nexcept MemoryError as error:\n    print("limited", repr(str(error)))\nprint(sys.stdin.buffer.read())\n'),
    ('i64', '3\n4\n', 'import sys\nstream = sys.stdin\nprint(stream.readlines())\n'),
    ('i64', '3\n4\n', 'import sys\nstream = sys.stdin.buffer\nprint(stream.readlines())\n'),
    ('i64', 'a\nb\nc\n', 'import sys\nstream = sys.stdin\nfirst = stream.readline()\nfor line in stream:\n    print(first.strip(), line.strip())\n'),
)


class StdinEdgeProtocols(unittest.TestCase):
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
