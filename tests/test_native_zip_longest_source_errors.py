"""zip_longest treats a source StopIteration as exhaustion and stops after any other error."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAMS = ('from itertools import zip_longest\n\ndef gain(value):\n    if value == 1:\n        raise ValueError("skip")\n    return value\n\ncursor = zip_longest(map(gain, [1, 2]), [10], fillvalue=-1)\ntry:\n    print(next(cursor))\nexcept ValueError as error:\n    print(str(error))\nprint(next(cursor, (0, 0)))\n',
            'from itertools import zip_longest\n\ndef gain(value):\n    if value == 1:\n        raise StopIteration("skip")\n    return value\n\ncursor = zip_longest(map(gain, [1, 2]), [10], fillvalue=-1)\nprint(next(cursor, (0, 0)))\nprint(next(cursor, (0, 0)))\n',
            'from itertools import zip_longest\ndef gain(value):\n    if value == 2:\n        raise ValueError("bad")\n    return value\ncursor = zip_longest(map(gain, [1, 2, 3]), [10, 20, 30, 40], \'ab\', fillvalue=0)\nprint(next(cursor))\ntry:\n    next(cursor)\nexcept ValueError as error:\n    print(\'ValueError\', error)\nprint(list(cursor))\nprint(list(zip_longest([1, 2, 3], \'xy\', [], fillvalue=None)))\n')


class ZipLongestSourceErrors(unittest.TestCase):
    def test_modes(self):
        for index, program in enumerate(PROGRAMS):
            with self.subTest(index=index):self.check('i64', program)

    def check(self, integer, PROGRAM):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
