"""math.prod keeps a bool start for empty input; stdin size TypeError texts; class attribute deletion."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'import math\n\nprint(math.prod([], start=True))\nprint(math.prod((), start=False))\n'),
    ('i64', '3\n', 'import math\nn = int(input())\nprint(math.prod(range(n), start=True), math.prod([True, True], start=True), math.prod([], start=n > 0), math.prod([n], start=False), math.prod([2, 3]))\n'),
    ('i64', '0\n', 'import math\nn = int(input())\nprint(math.prod(range(n), start=True), math.prod([True, True], start=True), math.prod([], start=n > 0), math.prod([n], start=False), math.prod([2, 3]))\n'),
    ('bigint', '4\n', 'import math\nn = int(input())\nprint(math.prod(range(n), start=True), math.prod([True, True], start=True), math.prod([], start=n > 0), math.prod([n], start=False), math.prod([2, 3]))\n'),
    ('i64', '', "import sys\ntry:\n    sys.stdin.read('x')\nexcept TypeError as e:\n    print(str(e))\ntry:\n    sys.stdin.readline('x')\nexcept TypeError as e:\n    print(str(e))\ntry:\n    sys.stdin.buffer.read('x')\nexcept TypeError as e:\n    print(str(e))\ntry:\n    sys.stdin.buffer.readline('x')\nexcept TypeError as e:\n    print(str(e))\n"),
    ('i64', '', 'class Plan:\n    items = [1]\n    score = 3\n\ndel Plan.items\ndel Plan.score\ntry:\n    print(Plan.score)\nexcept AttributeError as e:\n    print(str(e))\nPlan.score = 6\nprint(Plan.score)\n'),
)


class SmallBehaviors331(unittest.TestCase):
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
