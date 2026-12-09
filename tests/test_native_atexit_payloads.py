"""atexit callbacks: receivers with a custom __repr__, sys.stdout/sys.stderr methods and retained iterators or mappings."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i128', '', "import atexit\nclass Score:\n    def __repr__(self):\n        return 'four points'\n    def close(self):\n        print('closed')\n"
                 "atexit.register(Score().close)\nprint('end')\n"),
    ('i128', '', "import atexit,sys\ndef close():\n    print('closing',flush=True)\natexit.register(sys.stdout.flush)\natexit.register(close)\nprint('before',end=':')\n"),
    ('i64', '', "import atexit,sys\natexit.register(sys.stdout.write, 'bye\\n')\natexit.register(sys.stderr.write, 'err\\n')\nprint('main')\n"),
    ('i128', '', "import atexit\ndef drain(cursor):\n    print(list(cursor))\ncursor=iter([1,3,8])\natexit.register(drain,cursor)\nprint(next(cursor))\n"),
    ('bigint', '', "import atexit\ndef show(table, seen):\n    print(sorted(table.items()), sorted(seen))\nt={'a': 1}\ns={3, 4}\natexit.register(show, t, s)\nt['b']=2\ns.add(5)\n"),
    ('i64', '', "import atexit\nclass Bad:\n    def __repr__(self):\n        raise ValueError('bad repr')\n    def close(self):\n        raise ValueError('k')\n"
                "class Ok:\n    def __repr__(self):\n        print('repr called')\n        return 'four points'\n    def close(self):\n        print('closed')\n        raise ValueError('z')\n"
                "atexit.register(Bad().close)\natexit.register(Ok().close)\nprint('end')\n"),
)


def headers(text):
    return [line for line in text.splitlines() if line.startswith('Exception ignored') or ': ' in line and not line.startswith(' ')]


class AtexitPayloads(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer, compact=False))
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
                self.assertEqual(actual.returncode, expected.returncode)
                # Report headers and exception lines (CPython also prints source lines, which native tracebacks omit).
                self.assertEqual(headers(actual.stderr), headers(expected.stderr))


if __name__ == '__main__':
    unittest.main()
