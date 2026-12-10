"""A CR-terminated line is available without closing an interactive pipe."""
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from py2fastrust import TranspileOptions, transpile


SOURCE = '''rows = open(0)
print(repr(rows.readline()), flush=True)
print(repr(rows.readline()), flush=True)
print(repr(rows.readline()), flush=True)
print(repr(rows.read(1)), flush=True)
'''


class NativeOpenStdinLiveTests(unittest.TestCase):
    def exchange(self, command):
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            lines = []
            try:
                for data in (b'a\rb', b'\nc\r', b'\n', b'x'):
                    child.stdin.write(data)
                    child.stdin.flush()
                    ready, _, _ = select.select([child.stdout], [], [], 5)
                    self.assertTrue(ready, f'no flushed result after writing {data!r}')
                    lines.append(child.stdout.readline())
                remaining, error = child.communicate(timeout=10)
                self.assertEqual((child.returncode, remaining, error), (0, b'', b''))
                return lines
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate(timeout=10)

    def test_universal_newlines_with_an_open_writer(self):
        expected = self.exchange([sys.executable, '-I', '-S', '-c', SOURCE])
        with TemporaryDirectory(prefix='native-live-file0-') as directory:
            rust = Path(directory) / 'program.rs'
            binary = Path(directory) / 'program'
            for integer in ('i64', 'i128', 'bigint'):
                with self.subTest(integer=integer):
                    lowered = transpile(SOURCE, TranspileOptions(integer=integer, filename='reader.py', license='none'))
                    self.assertTrue(lowered.success, lowered.diagnostics)
                    self.assertEqual(lowered.backend, 'native')
                    rust.write_text(lowered.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', '-D', 'warnings', str(rust), '-o', str(binary)],
                                           capture_output=True, text=True, timeout=120)
                    self.assertEqual(built.returncode, 0, built.stderr)
                    self.assertEqual(self.exchange([str(binary)]), expected)
