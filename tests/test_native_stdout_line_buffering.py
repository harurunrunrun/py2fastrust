"""Canonical text output observes CPython's TTY line buffering."""
import errno
import os
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from py2fastrust import TranspileOptions, transpile

if os.name == 'posix':
    import pty
    import termios


EXACT = '''import sys
sys.stdout.write('0 0\\n')
sys.stdin.readline()
'''


LINES = '''import sys
write = sys.stdout.write
write("pending ")
write("progress\\r")
print("first\\n", "after", end="")
sys.stdin.readline()
'''


def available(fd, timeout):
    output = bytearray()
    while select.select([fd], [], [], timeout)[0]:
        try:
            chunk = os.read(fd, 4096)
        except OSError as error:
            if error.errno != errno.EIO:raise
            break
        if not chunk:break
        output.extend(chunk)
        timeout = 0.05
    return bytes(output)


@unittest.skipUnless(os.name == 'posix', 'requires a pseudo-terminal')
class NativeStdoutLineBufferingTests(unittest.TestCase):
    def observe(self, command, terminal):
        master = slave = None
        try:
            if terminal:
                master, slave = pty.openpty()
                attrs = termios.tcgetattr(slave)
                attrs[1] &= ~termios.OPOST
                termios.tcsetattr(slave, termios.TCSANOW, attrs)
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=slave if terminal else subprocess.PIPE,
                                  stderr=subprocess.PIPE) as child:
                if terminal:
                    os.close(slave)
                    slave = None
                try:
                    early = available(master if terminal else child.stdout.fileno(), 0.75 if terminal else 0.2)
                    tail, stderr = child.communicate(b'1\n', timeout=5)
                    self.assertEqual((child.returncode, stderr), (0, b''))
                    return early, available(master, 0) if terminal else tail
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.communicate(timeout=5)
        finally:
            for fd in (slave, master):
                if fd is not None:os.close(fd)

    def check(self, source, early, tail):
        expected = {True: (early, tail), False: (b'', early + tail)}
        oracle = [sys.executable, '-I', '-S', '-c', source]
        for terminal, result in expected.items():
            self.assertEqual(self.observe(oracle, terminal), result)
        with TemporaryDirectory(prefix='pytors-line-buffering-') as directory:
            root = Path(directory)
            for integer in ('i64', 'bigint'):
                with self.subTest(integer=integer):
                    result = transpile(source, TranspileOptions(integer=integer, license='none'))
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertEqual(result.backend, 'native')
                    rust, executable = root / 'program.rs', root / 'program'
                    rust.write_text(result.rust_source)
                    build = subprocess.run(['rustc', '--edition=2021', '-O', '-D', 'warnings', str(rust), '-o', str(executable)],
                                           capture_output=True, text=True, timeout=120)
                    self.assertEqual(build.returncode, 0, build.stderr)
                    for terminal, observed in expected.items():
                        self.assertEqual(self.observe([str(executable)], terminal), observed)

    def test_stdout_write_reaches_terminal_before_readline(self):
        self.check(EXACT, b'0 0\n', b'')

    def test_carriage_return_and_individual_print_pieces(self):
        self.check(LINES, b'pending progress\rfirst\n', b' after')
