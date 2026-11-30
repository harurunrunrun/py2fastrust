"""input() flushes pending output for interactive peers; regular-file stdin keeps output identical."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from py2fastrust import transpile, TranspileOptions


PROGRAMS = {
    'ordinary': '''n = int(input())
for i in range(n):
    print("ask", i)
    value = int(input())
    print("got", value * 2)
print("done")
''',
    'frames': '''class Echo:
    def __init__(self):
        self.count = 0
    def ask(self, i):
        print("ask", i)
        self.count += 1
        return int(input())
echo = Echo()
n = int(input())
for i in range(n):
    print("got", echo.ask(i) * 2)
print("done", echo.count)
''',
}


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeInputFlushTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.binaries = {}
        for name, source in PROGRAMS.items():
            result = transpile(source, TranspileOptions(filename=name + '.py'))
            assert result.success, result.diagnostics
            path = Path(cls.folder.name) / (name + '.rs')
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=120)
            assert built.returncode == 0, built.stderr
            cls.binaries[name] = path.with_suffix('')

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_pipe_peer_sees_each_prompt_before_answering(self):
        for name, binary in self.binaries.items():
            with self.subTest(name=name):
                process = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
                try:
                    process.stdin.write('3\n')
                    process.stdin.flush()
                    for i in range(3):
                        # The peer answers only after reading the prompt.
                        self.assertEqual(process.stdout.readline(), 'ask %d\n' % i)
                        process.stdin.write('%d\n' % (i + 10))
                        process.stdin.flush()
                        if i < 2:
                            self.assertEqual(process.stdout.readline(), 'got %d\n' % (2 * (i + 10)))
                    process.stdin.close()
                    rest = process.stdout.read()
                    self.assertEqual(process.wait(timeout=10), 0)
                finally:
                    if process.poll() is None:
                        process.kill()
                self.assertTrue(rest.startswith('got 24\ndone'))

    def test_regular_file_stdin_matches_cpython(self):
        data = '4\n1\n2\n3\n4\n'
        for name, binary in self.binaries.items():
            with self.subTest(name=name), tempfile.NamedTemporaryFile('w+') as stdin:
                stdin.write(data)
                stdin.flush()
                stdin.seek(0)
                expected = subprocess.run([sys.executable, '-I', '-c', PROGRAMS[name]], stdin=stdin, capture_output=True, text=True, timeout=10)
                stdin.seek(0)
                actual = subprocess.run([str(binary)], stdin=stdin, capture_output=True, text=True, timeout=10,
                                        env={**os.environ, 'PATH': '/pytors-no-runtime-dependencies'})
                self.assertEqual(actual.stdout, expected.stdout)
                self.assertEqual(actual.returncode, 0)


if __name__ == '__main__':
    unittest.main()
