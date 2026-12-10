"""map/zip strict= values with source __bool__ are tested once at construction."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


CASES = (
    ('i64', '', 'class Strict:\n    def __bool__(self):\n        return True\n\nprint(list(map(abs, [-1], strict=Strict())))\n'),
    ('i64', '', 'class Strict:\n    def __bool__(self):\n        return True\n\nprint(list(zip([1], [2], strict=Strict())))\n'),
    ('i64', '2\n', "class Flag:\n    def __init__(self, on):\n        self.on = on\n    def __bool__(self):\n        print('asked', self.on)\n        return self.on\nn = int(input())\nprint(list(zip([1, 2], [3], strict=Flag(False))))\ntry:\n    print(list(zip(range(n), [3], strict=Flag(True))))\nexcept ValueError as error:\n    print(str(error))\nprint(list(map(pow, [2, 3], [n, n], strict=Flag(True))))\n"),
    ('bigint', '1\n', "class Flag:\n    def __init__(self, on):\n        self.on = on\n    def __bool__(self):\n        print('asked', self.on)\n        return self.on\nn = int(input())\nprint(list(zip([1, 2], [3], strict=Flag(False))))\ntry:\n    print(list(zip(range(n), [3], strict=Flag(True))))\nexcept ValueError as error:\n    print(str(error))\nprint(list(map(pow, [2, 3], [n, n], strict=Flag(True))))\n"),
)


class StrictTruth(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_keyword_count_precedes_names_and_positional_arity(self):
        compare(self, '''class Flag:
    def __bool__(self):
        print('unexpected truth test')
        return True

def mark(label, value):
    print(label)
    return value

try:
    map(abs, mark('iterable', [1]), strict=mark('strict', Flag()), flag=mark('flag', False))
except TypeError as error:
    print(str(error))

try:
    zip([1], flag=False, extra=1, third=2)
except TypeError as error:
    print(str(error))

try:
    map(strict=True, flag=False)
except TypeError as error:
    print(str(error))

try:
    map(flag=False)
except TypeError as error:
    print(str(error))

print(list(map(abs, [-1], strict=True)), list(zip([1], [2], strict=True)))
''', '')

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer))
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


if __name__ == '__main__':
    unittest.main()
