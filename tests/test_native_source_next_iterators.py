"""Source iterators: __iter__ results defining __next__ drive loops and consumers until StopIteration."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'class Cursor:\n    def __init__(self):\n        self.step = 0\n\n    def __iter__(self):\n        return self\n\n    def __next__(self):\n        self.step += 1\n        if self.step > 2:\n            raise StopIteration\n        return self.step\n\nfor item in Cursor():\n    print(item)\n'),
    ('i64', '4\n', "class Countdown:\n    def __init__(self, start):\n        self.start = start\n    def __iter__(self):\n        return CountdownIterator(self.start)\nclass CountdownIterator:\n    def __init__(self, value):\n        self.value = value\n    def __iter__(self):\n        return self\n    def __next__(self):\n        if self.value <= 0:\n            raise StopIteration('done')\n        self.value -= 1\n        return self.value\nclass Broken:\n    def __iter__(self):\n        return self\n    def __next__(self):\n        raise ValueError('broken cursor')\nn = int(input())\nprint(list(Countdown(n)), sum(Countdown(n)), [x * x for x in Countdown(3)], max(Countdown(n)))\nfor a in Countdown(2):\n    for b in Countdown(2):\n        print(a, b)\ntry:\n    for item in Broken():\n        print(item)\nexcept ValueError as error:\n    print('error', str(error))\nit = iter(Countdown(3))\nprint(next(it), next(it), list(it))\n"),
    ('bigint', '5\n', "class Countdown:\n    def __init__(self, start):\n        self.start = start\n    def __iter__(self):\n        return CountdownIterator(self.start)\nclass CountdownIterator:\n    def __init__(self, value):\n        self.value = value\n    def __iter__(self):\n        return self\n    def __next__(self):\n        if self.value <= 0:\n            raise StopIteration('done')\n        self.value -= 1\n        return self.value\nclass Broken:\n    def __iter__(self):\n        return self\n    def __next__(self):\n        raise ValueError('broken cursor')\nn = int(input())\nprint(list(Countdown(n)), sum(Countdown(n)), [x * x for x in Countdown(3)], max(Countdown(n)))\nfor a in Countdown(2):\n    for b in Countdown(2):\n        print(a, b)\ntry:\n    for item in Broken():\n        print(item)\nexcept ValueError as error:\n    print('error', str(error))\nit = iter(Countdown(3))\nprint(next(it), next(it), list(it))\n"),
)


class SourceNextIterators(unittest.TestCase):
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
