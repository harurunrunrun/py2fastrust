"""Sort failure partial states (listsort port), nlargest(1)/nsmallest(1) as max/min, zero-sized sort elements."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

CASES = [('', "for data in ([1, 2, None], [3, None, 1, 2], [None, 5, 4], [2, 1, 'a', 0]):\n    for reverse in (False, True):\n        values = list(data)\n        try:\n            values.sort(reverse=reverse)\n        except TypeError as error:\n            print(str(error))\n        print(values)\nnums = [5, 3, 8, 1]\nnums.sort(reverse=True)\nprint(nums, sorted([3, 1, 2], reverse=True))\n"), ('', "from heapq import nlargest, nsmallest\nfor f in (nlargest, nsmallest):\n    try:\n        f(1, [1, None])\n    except TypeError as error:\n        print(str(error))\n    print(f(1, [3, 1, 4, 1, 5]), f(1, []), f(1, [2, 7, 7, 1], key=lambda v: -v), f(2, [5, 3, 9]), f(1, ['b', 'a']))\n"), ('', 'values = [None]\ntry:\n    values.sort()\nexcept ValueError as error:\n    print(str(error))\nprint(values)\n'), ('', 'values = [None, None]\n\ndef priority(item):\n    return 0.5\n\ntry:\n    values.sort(key=priority)\nexcept ValueError as error:\n    print(str(error))\nprint(values)\n'), ('', 'values = [(None, None)]\ntry:\n    values.sort()\nexcept ValueError as error:\n    print(str(error))\nprint(values)\n')]


class SortSelectionStates(unittest.TestCase):
    def test_cases(self):
        for index, (stdin, source) in enumerate(CASES):
            for integer in ('i64',):
                with self.subTest(index=index, integer=integer):
                    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                    result = transpile(source, TranspileOptions(license='none', integer=integer))
                    self.assertTrue(result.success, result.diagnostics)
                    directory = Path(tempfile.mkdtemp())
                    try:
                        (directory / 'main.rs').write_text(result.rust_source)
                        built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory, capture_output=True, text=True, timeout=600)
                        self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                        actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                    finally:
                        shutil.rmtree(directory)
                    self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
