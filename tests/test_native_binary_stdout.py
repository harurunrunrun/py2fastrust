"""CPython ordering for binary stdout, pending text and raw writes."""
import os
import shutil
import unittest

import test_native_stdio as stdio


@unittest.skipUnless(shutil.which('rustc') and os.name == 'posix', 'requires rustc and raw stdout')
class BinaryStdoutTests(unittest.TestCase):
    setUpClass=classmethod(stdio.NativeStdioTests.setUpClass.__func__)
    tearDownClass=classmethod(stdio.NativeStdioTests.tearDownClass.__func__)
    compile=stdio.NativeStdioTests.compile
    differential=stdio.NativeStdioTests.differential

    def test_binary_bytes_and_saved_writer(self):
        self.differential("""import sys
sys.stdout.buffer.write(b'A')
buffer = sys.stdout.buffer
write = buffer.write
print(write(bytearray(b'\\xff\\x00')))
try:
    write('invalid')
except TypeError as error:
    print(error)
""", profiles=(False,True))

    def test_raw_output_and_binary_flush_leave_pending_text(self):
        self.differential("""import os, sys
sys.stdout.write('text')
out = sys.stdout.buffer
out.write(b'-bin-')
os.write(1, b'raw|')
out.flush()
os.write(1, b'|raw2|')
sys.stdout.flush()
out.write(b'-end')
""", profiles=(False,True))

    def test_text_chunk_and_binary_shutdown_order(self):
        self.differential("""import atexit, sys
def finish():
    sys.stdout.write('done')
    sys.stdout.buffer.write(b'-callback-')
atexit.register(finish)
sys.stdout.write('p')
sys.stdout.buffer.write(b'bin')
sys.stdout.write('X'*8192)
sys.stdout.buffer.write(b'end')
""", profiles=(False,True))
