"""Independent CP comparisons for termination tuple and mapping payloads."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('sys_dynamic_tuple',
     '''import sys
sys.exit(tuple(map(int,input().split())))
''',
     ('\n', '7\n', '7 8\n')),
    ('empty_element_tuple',
     '''import sys
sys.exit(tuple([]))
''',
     ('',)),
    ('none_element_tuple',
     '''import sys
sys.exit(tuple([None]))
''',
     ('',)),
    ('bool_element_tuple',
     '''import sys
sys.exit(tuple([True]))
''',
     ('',)),
    ('nested_empty_tuple',
     '''import sys
sys.exit(tuple([()]))
''',
     ('',)),
    ('nested_single_tuple',
     '''import sys
sys.exit(tuple([(7,)]))
''',
     ('',)),
    ('shared_list_element',
     '''import sys
values=[1]
class Change:
 def __enter__(self):return self
 def __exit__(self,a,b,c):values.append(2);return False
with Change():sys.exit(tuple([values]))
''',
     ('',)),
    ('site_empty_dict',
     '''exit({})
''',
     ('',)),
    ('sys_empty_dict',
     '''import sys
sys.exit({})
''',
     ('',)),
    ('sys_nonempty_dict',
     '''import sys
sys.exit({"a":[1]})
''',
     ('',)),
    ('sys_mapping_cleanup_mutation',
     '''import sys
payload={}
class Change:
 def __enter__(self):return self
 def __exit__(self,a,b,c):payload["a"]=[1,2];return False
with Change():sys.exit(payload)
''',
     ('',)),

)


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class ExitPayloadExecutionTests(unittest.TestCase):
    def test_runtime_tuple_and_mapping_payloads(self):
        for name, source, inputs in CASES:
            with self.subTest(source=name):
                self.exercise(source, inputs)

    def test_deferred_instance_display_sees_cleanup_and_skips_suppressed_exit(self):
        self.exercise('''import sys

class Stop:
    def __init__(self):
        self.text = 'early'

    def __str__(self):
        print('display', self.text)
        return self.text

class Suppress:
    def __enter__(self): pass
    def __exit__(self, kind, error, trace): return True

class Change:
    def __enter__(self): pass
    def __exit__(self, kind, error, trace):
        print('cleanup')
        value.text = 'late'

value = Stop()
print('begin')
with Suppress():
    sys.exit(value)
print('continued')
with Change():
    sys.exit(value)
''', ('',), integers=('i64', 'bigint'))

    def test_display_failures_print_an_empty_line_and_keep_exit_status_one(self):
        self.exercise('''import sys

class Failure:
    def __str__(self):
        print('value error')
        raise ValueError('hidden')

class NonText:
    def __str__(self):
        print('non-text')
        return 42

class LaterExit:
    def __str__(self):
        print('nested exit')
        sys.exit(7)

mode = int(input())
if mode == 0:
    sys.exit(Failure())
if mode == 1:
    sys.exit(NonText())
sys.exit(LaterExit())
''', ('0\n', '1\n', '2\n'), integers=('i64', 'bigint'))

    def test_instance_display_precedes_atexit_and_retains_module_mutations(self):
        self.exercise('''import atexit, sys

message = 'before'
state = [0]

def finished():
    print('atexit', state[0])

class Stop:
    def __str__(self):
        print('display', message)
        state[0] = 9
        return message

atexit.register(finished)
try:
    sys.exit(Stop())
finally:
    message = 'after'
''', ('',), integers=('i64', 'bigint'))

    def test_display_failure_in_exception_context_uses_cpython_placeholder(self):
        from tests.test_native_exception_exit_integration import NativeExceptionExitIntegrationTests
        NativeExceptionExitIntegrationTests.exercise(self, '''import sys

class Stop:
    def __str__(self):
        print('display')
        raise ValueError('display failure')

try:
    sys.exit(Stop())
finally:
    raise RuntimeError('cleanup failure')
''')

    def test_display_keeps_buffered_stdout_order_with_and_without_atexit(self):
        source = '''import sys

class Stop:
    def __str__(self):
        print('display')
        return 'status'

print('before')
sys.exit(Stop())
'''
        self.exercise(source, ('',), integers=('i64',), merged=True)
        hook = "import atexit\natexit.register(print, 'atexit')\n"
        self.exercise(hook + source, ('',), integers=('i64',), merged=True)

    def exercise(self, source, inputs, *, integers=("i64", "i128", "bigint"), merged=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            main = root / "main.py"
            main.write_text(source)
            # Site must be enabled: exit and quit are actual Quitter objects.
            references = [subprocess.run(
                [sys.executable, str(main)], input=data, text=True,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT if merged else subprocess.PIPE, timeout=15,
            ) for data in inputs]
            for integer in integers:
                with self.subTest(integer=integer):
                    result = transpile(source, TranspileOptions(
                        filename=str(main), integer=integer, license="none",
                    ))
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertEqual(result.backend, "native")
                    self.assertLess(len(result.rust_source.encode()), 512 * 1024)
                    for marker in ("enum Value", "enum Op", "struct Runtime", "struct PegParser"):
                        self.assertNotIn(marker, result.rust_source)
                    rust = root / (integer + ".rs")
                    rust.write_text(result.rust_source)
                    for optimized in (False, True):
                        with self.subTest(optimized=optimized):
                            binary = root / (integer + ("_release" if optimized else "_debug"))
                            build = subprocess.run(
                                ["rustc", "--edition=2021", "--crate-name", "exit_payloads",
                                 *(["-O"] if optimized else []), str(rust), "-o", str(binary)],
                                text=True, capture_output=True, timeout=180,
                            )
                            self.assertEqual(build.returncode, 0, build.stderr)
                            for data, expected in zip(inputs, references):
                                with self.subTest(stdin=data):
                                    actual = subprocess.run(
                                        [str(binary)], input=data, text=True,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT if merged else subprocess.PIPE, timeout=15,
                                        env={**os.environ, "PATH": "/no-python", "PYTHONPATH": "/no-python"},
                                    )
                                    self.assertEqual(actual.returncode, expected.returncode, actual.stderr)
                                    self.assertEqual(actual.stdout, expected.stdout)
                                    self.assertEqual(actual.stderr, expected.stderr)


if __name__ == "__main__":
    unittest.main()
