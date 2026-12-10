"""Canonical stdin.buffer methods over one shared native read-ahead state."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


SHARED = '''import sys

stream = sys.stdin.buffer
once = stream.read1
preview = stream.peek
transfer = stream.readinto

print(once(0), once(1), preview(1), preview(-3))
row = bytearray(b"-----")
alias = row
print(transfer(bytearray()), transfer(row), bytes(alias))
print(stream.readline(), stream.read(), once(), preview(), transfer(row), bytes(row))
'''


TEXT = '''import sys

stream = sys.stdin.buffer
target = bytearray(b"XXXX")
view = memoryview(target)
print(stream.readinto(view), bytes(target))
print(sys.stdin.read(1))
print(stream.peek(1), stream.readinto(bytearray(0)))
print(sys.stdin.readline(), stream.read1(2))
view.release()
try:
    stream.readinto(view)
except TypeError as error:
    print(str(error))
'''


ERRORS = '''import sys

data = sys.stdin.buffer
for size in (None, 1.5):
    try:
        data.read1(size)
    except TypeError as error:
        print(str(error))
    try:
        data.peek(size)
    except TypeError as error:
        print(str(error))
try:
    data.read1(1, 2)
except TypeError as error:
    print(str(error))
try:
    data.peek(size=0)
except TypeError as error:
    print(str(error))
try:
    data.readinto(b"no")
except TypeError as error:
    print(str(error))
try:
    data.readinto()
except TypeError as error:
    print(str(error))
print(data.read1(1))
'''


REGULAR = '''import sys

data = sys.stdin.buffer
print(len(data.read1(1)), len(data.peek(1)))
print(len(data.read1(3)), len(data.read1(300000)))
row = bytearray(140000)
print(data.readinto(row), row[0], row[-1])
print(len(data.read1()), len(data.peek()))
'''


class NativeBufferedStdinTests(unittest.TestCase):
    def test_shared_position_saved_methods_short_read_and_eof(self):
        compare(self, SHARED, 'A7\n\nB!', integers=('i64', 'bigint'))

    def test_text_decoded_lookahead_and_writable_view(self):
        compare(self, TEXT, 'A7\nB8\nrest', integers=('i64', 'bigint'))

    def test_argument_errors_precede_consumption(self):
        compare(self, ERRORS, 'A7\n', integers=('i64', 'bigint'))

    def test_buffer_sizes_and_raw_read1_on_redirected_input(self):
        with tempfile.TemporaryDirectory(prefix='pytors-stdin-binary-') as directory:
            root = Path(directory)
            python_file = root / 'program.py'
            python_file.write_text(REGULAR)
            data = root / 'data'
            data.write_bytes(b'0123456789' * 49000)
            with data.open('rb') as source:
                source.seek(13)
                expected = subprocess.run([sys.executable, '-I', '-S', str(python_file)], stdin=source,
                                          capture_output=True, timeout=20, check=True)
            result = transpile(REGULAR, TranspileOptions(filename=str(python_file), license='none'))
            self.assertTrue(result.success, result.diagnostics)
            rust = root / 'program.rs'
            binary = root / 'program'
            rust.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(rust), '-o', str(binary)],
                                   capture_output=True, text=True, timeout=120)
            self.assertEqual(built.returncode, 0, built.stderr)
            self.assertNotIn('warning', built.stderr)
            with data.open('rb') as source:
                source.seek(13)
                native = subprocess.run([str(binary)], stdin=source, capture_output=True, timeout=20, check=True)
            self.assertEqual(native.stdout, expected.stdout)
            self.assertEqual(native.stderr, expected.stderr)

    def test_prior_reader_keeps_fast_stdin_storage(self):
        source = 'import sys\nline = sys.stdin.buffer.readline\nprint(line())\n'
        result = transpile(source, TranspileOptions(license='none'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('struct NativeBufferedStdin', result.rust_source)
