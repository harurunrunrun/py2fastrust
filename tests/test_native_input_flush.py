"""A regular-file stdin does not suppress the observable input() flush."""
import os
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from py2fastrust import TranspileOptions, transpile


SOURCE = '''import time

print("READY", end=" ")
value = input()
time.sleep(0.8)
print(value)
'''


@unittest.skipUnless(os.name == "posix", "requires pipe selection")
class InputFlushTests(unittest.TestCase):
    def observe_output(self, command, data):
        with data.open('rb') as stream, subprocess.Popen(
                command, stdin=stream, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                ready, _, _ = select.select([child.stdout], [], [], 0.5)
                early = os.read(child.stdout.fileno(), 64) if ready else b''
                tail, stderr = child.communicate(timeout=5)
                self.assertEqual((child.returncode, stderr), (0, b''))
                return early, tail
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate(timeout=5)

    def test_flush_before_builtin_input_with_redirected_stdin(self):
        with TemporaryDirectory(prefix='pytors-input-flush-') as directory:
            root = Path(directory)
            data = root / 'data.in'
            data.write_bytes(b'RANK\n')
            expected = self.observe_output([sys.executable, '-I', '-c', SOURCE], data)
            self.assertEqual(expected, (b'READY ', b'RANK\n'))
            for integer in ('i64', 'i128', 'bigint'):
                with self.subTest(integer=integer):
                    result = transpile(SOURCE, TranspileOptions(integer=integer, license='none'))
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertEqual(result.backend, 'native')
                    rust, binary = root / 'reader.rs', root / 'reader'
                    rust.write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', '-D', 'warnings',
                                            str(rust), '-o', str(binary)],
                                           capture_output=True, text=True, timeout=120)
                    self.assertEqual(built.returncode, 0, built.stderr)
                    self.assertEqual(self.observe_output([str(binary)], data), expected)
