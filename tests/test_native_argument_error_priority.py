"""Argument errors follow CPython priority: reduce hints, islice stop first, clinic total counts."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from functools import reduce\nfrom operator import add\ntry:\n    print(reduce(add,[1,2],initialize=3))\nexcept TypeError as e: print(str(e))\ntry:\n    print(reduce(add,[1,2],x=3))\nexcept TypeError as e: print(str(e))\n'),
    ('i64', '', "from itertools import islice\ndata = [3, 4, 5]\nfor start, stop in ((1.0, -1), (1.0, 2), (-1, 'x'), (0, 2)):\n    try:\n        print(list(islice(data, start, stop)))\n    except ValueError as error:\n        print(str(error))\nfor step in (0, 1.5, 1):\n    try:\n        print(list(islice(data, 0, 2, step)))\n    except ValueError as error:\n        print(str(error))\n"),
    ('i64', '', 'from itertools import repeat\nfor make in (lambda: repeat(1, 2, times=3), lambda: repeat(object=1, times=2, unused=3), lambda: repeat(1, unused=3), lambda: repeat(1, object=2)):\n    try:\n        print(list(make()))\n    except TypeError as error:\n        print(str(error))\n'),
    ('i64', '', 'cases = [lambda: "aba".replace(count=1, bad=2, another=3, another2=4), lambda: "aba".replace("a", count=1, bad=2), lambda: "aba".replace("a", "b", 1, 2),\n         lambda: "aba".replace(bad=1), lambda: "A:B".split(":", None, maxsplit=1), lambda: b"A:B".split(b":", 1, unused=1), lambda: "A".split(bad=1),\n         lambda: "A".split(sep=":", maxsplit=1, x=2), lambda: "A B".rsplit(None, 1, maxsplit=2)]\nfor case in cases:\n    try:\n        print(case())\n    except TypeError as error:\n        print(str(error))\n'),
)


class ArgumentErrorPriority(unittest.TestCase):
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
