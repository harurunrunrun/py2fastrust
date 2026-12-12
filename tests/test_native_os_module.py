"""os.read/os.write on standard descriptors and borrowed bytes field reads."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CHUNKS = '''import os
data = b""
while True:
    chunk = os.read(0, 7)
    if not chunk:
        break
    data += chunk
values = list(map(int, data.split()))
print(len(values), sum(values))
os.write(1, b"raw\\n")
print("after")
written = os.write(2, b"to stderr\\n")
print(written, os.read(0, 5))
'''

FASTIO = '''import atexit
import os
import sys


class Reader:
    def __init__(self):
        self.ibuf = bytes()
        self.obuf = []
        self.pil = 0
        self.pir = 0
        atexit.register(self.flush)
        sys.stdin, sys.stdout = None, None

    def load(self):
        self.ibuf = self.ibuf[self.pil:]
        self.ibuf += os.read(0, 64)
        self.pil = 0
        self.pir = len(self.ibuf)

    def flush(self):
        os.write(1, "".join(self.obuf).encode())

    def read(self):
        if self.pir - self.pil < 16:
            self.load()
        minus = 0
        x = 0
        while self.ibuf[self.pil] < 45:
            self.pil += 1
        if self.ibuf[self.pil] == 45:
            minus = 1
            self.pil += 1
        while self.pil < len(self.ibuf) and self.ibuf[self.pil] >= 48:
            x = x * 10 + (self.ibuf[self.pil] & 15)
            self.pil += 1
        return -x if minus else x


reader = Reader()
n = reader.read()
total = 0
for _ in range(n):
    total += reader.read()
reader.obuf.append(str(total) + " " + str(reader.ibuf[reader.pil - 1]) + "\\n")
'''

ERRORS = '''class Box:
    def __init__(self, data):
        self.data = data
        self.at = 0

    def get(self, step):
        return self.data[self.at + step]


box = Box(b"abc")
print(box.get(0), box.get(2), box.get(-1), len(box.data))
try:
    box.get(3)
except IndexError as error:
    print("IndexError", error)
empty = Box(b"")
del empty.data
try:
    empty.get(0)
except AttributeError as error:
    print("AttributeError", error)
'''


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class OsModuleExecution(unittest.TestCase):
    def run_both(self, source, data, integer='i64'):
        result = transpile(source, TranspileOptions(integer=integer, arithmetic='python', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        with tempfile.TemporaryDirectory(prefix='pytors-os-') as directory:
            path = Path(directory) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            actual = subprocess.run([str(path.with_suffix(''))], input=data, capture_output=True, text=True, timeout=30)
        expected = subprocess.run([sys.executable, '-c', source], input=data, capture_output=True, text=True, timeout=30)
        return actual, expected, result.rust_source

    def test_chunked_reads_and_ordered_writes(self):
        data = ' '.join(str(i * 37 % 1000) for i in range(300)) + '\n'
        actual, expected, _ = self.run_both(CHUNKS, data)
        self.assertEqual((actual.returncode, actual.stdout, actual.stderr), (expected.returncode, expected.stdout, expected.stderr))

    def test_fast_reader_class_with_replaced_streams(self):
        numbers = [((i * 7919) % 20001) - 10000 for i in range(500)]
        data = f'{len(numbers)}\n' + '\n'.join(map(str, numbers)) + '\n'
        for integer in ('i64', 'bigint'):
            with self.subTest(integer=integer):
                actual, expected, rust = self.run_both(FASTIO, data, integer)
                self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)
                self.assertIn('class_view_', rust)
                # The view borrows the buffer; it must not copy it per read.
                self.assertNotIn('.map(|value|f(&value))', rust)

    def test_bytes_field_items_keep_python_errors_and_order(self):
        actual, expected, _ = self.run_both(ERRORS, '')
        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)

    def test_invalid_length_raises_like_cpython(self):
        actual, expected, _ = self.run_both('import os\nprint(os.read(0, -1))\n', 'x')
        self.assertEqual(actual.returncode, expected.returncode)
        self.assertEqual(actual.stderr.strip().splitlines()[-1], expected.stderr.strip().splitlines()[-1])

    @unittest.skipUnless(os.name == 'posix', 'requires a raw stdin descriptor')
    def test_raw_reads_skip_binary_and_text_read_ahead(self):
        programs = (
            'import sys, os\nprint(sys.stdin.buffer.read(1))\nprint(os.read(0, 1))\n'
            'print(sys.stdin.buffer.read())\n',
            'import sys, os\nprint(os.read(0, 1))\nprint(sys.stdin.read(1))\n'
            'print(os.read(0, 1))\nprint(sys.stdin.read())\n',
            'import sys, os\nprint(sys.stdin.buffer.peek(1))\nprint(os.read(0, 1))\n'
            'print(sys.stdin.buffer.read1())\n',
        )
        for source in programs:
            for integer in ('i64', 'bigint'):
                with self.subTest(source=source, integer=integer):
                    actual, expected, _ = self.run_both(source, 'abc\n', integer)
                    self.assertEqual((actual.returncode, actual.stdout, actual.stderr),
                                     (expected.returncode, expected.stdout, expected.stderr))


class OsModuleBoundaries(unittest.TestCase):
    def test_other_descriptors_and_observed_stream_replacement_are_rejected(self):
        for source, fragment in (('import os\nos.read(3, 1)\n', 'standard descriptor'),
                                 ('import os\nfd = 1\nos.write(fd, b"x")\n', 'standard descriptor'),
                                 ('import sys\nsys.stdout = None\nprint(1)\n', 'replacing sys.stdout'),
                                 ('import sys\nsys.stdin = None\nx = input()\n', '')):
            with self.subTest(source=source):
                result = transpile(source, TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertEqual(result.diagnostics[0].code, 'E006')
                self.assertIn(fragment, result.diagnostics[0].message)


if __name__ == '__main__':
    unittest.main()
