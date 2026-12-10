"""The single-buffer adapter rejects competing standard-input readers by identity."""
import subprocess
import sys
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeOpenStdinOwnershipTests(unittest.TestCase):
    def assert_buffer_diagnostic(self, source):
        for integer in ('i64', 'i128', 'bigint'):
            with self.subTest(integer=integer, source=source):
                result = transpile(source, TranspileOptions(integer=integer, filename='readers.py', license='none'))
                self.assertFalse(result.success)
                diagnostic, = result.diagnostics
                self.assertEqual(diagnostic.code, 'E006')
                self.assertEqual(diagnostic.filename, 'readers.py')
                self.assertEqual(diagnostic.line, next(i for i, line in enumerate(source.splitlines(), 1) if 'open(0)' in line))
                self.assertIn('independent standard-input buffers', diagnostic.message)

    def test_reported_sys_stdin_alias(self):
        source = '''from sys import stdin as stream

opened = open(0)
print(repr(stream.readline()), repr(opened.readline()))
'''
        python = subprocess.run([sys.executable, '-I', '-S', '-c', source], input='one\ntwo\n', capture_output=True, text=True, check=True, timeout=10)
        self.assertEqual(python.stdout, "'one\\n' ''\n")
        self.assert_buffer_diagnostic(source)

    def test_other_bound_readers_and_evaluation_order(self):
        for source in (
            'from builtins import input as read\nprint(read(), open(0).readline())\n',
            'from sys import stdin as stream\nread = stream.buffer.readline\nf = open(0)\nprint(read(), f.readline())\n',
            'import sys as module\nf = open(0)\nprint(module.stdin.readlines(), f.read())\n',
            'from sys import stdin as stream\nfor line in stream:\n    print(line)\nprint(open(0).read())\n',
            'from os import read as raw\nf = open(0)\nprint(raw(0, 1), f.read())\n',
        ):
            self.assert_buffer_diagnostic(source)

    def test_shadowed_input_and_unused_stream_are_allowed(self):
        compare(self, '''from sys import stdin as stream

def input():
    return 4

print(input(), repr(open(0).readline()))
''', 'text\n')
