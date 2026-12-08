"""print(file=writer) calls a source write method per piece and flush when requested."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'class Report:\n    def write(self, data):\n        print(repr(data))\nprint(7, file=Report())\n'),
    ('i64', '3\n', "class Collector:\n    def __init__(self):\n        self.parts = []\n        self.flushes = 0\n    def write(self, text):\n        self.parts.append(text)\n        return len(text)\n    def flush(self):\n        self.flushes += 1\nn = int(input())\nsink = Collector()\nprint(n, 'a', [n, 2], None, 2.5, sep=', ', end='|\\n', file=sink)\nprint(file=sink)\nprint('x', n > 2, file=sink, flush=True)\nprint('y', file=sink, flush=n > 5)\nprint(sink.parts, sink.flushes)\n"),
    ('bigint', '7\n', "class Collector:\n    def __init__(self):\n        self.parts = []\n        self.flushes = 0\n    def write(self, text):\n        self.parts.append(text)\n        return len(text)\n    def flush(self):\n        self.flushes += 1\nn = int(input())\nsink = Collector()\nprint(n, 'a', [n, 2], None, 2.5, sep=', ', end='|\\n', file=sink)\nprint(file=sink)\nprint('x', n > 2, file=sink, flush=True)\nprint('y', file=sink, flush=n > 5)\nprint(sink.parts, sink.flushes)\n"),
    ('i64', '2\n', 'import sys\nn = int(input())\nout = sys.stdout\nprint(n, file=out)\nprint(n + 1, file=sys.stdout, flush=True)\n'),
)


class PrintWriters(unittest.TestCase):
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
