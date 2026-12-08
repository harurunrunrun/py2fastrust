"""itertools.cycle saves source items, replays them, and keeps source errors and identities."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('5\n4 7 9\n', "from itertools import cycle\nimport itertools\n\nturns = int(input())\nwaypoints = list(map(int, input().split()))\npatrol = cycle(waypoints)\nfor _ in range(turns):\n    print(next(patrol, -1))\nempty = itertools.cycle([])\nprint(next(empty, 'none'), list(empty))\nwords = cycle(x * 2 for x in waypoints)\nprint([next(words) for _ in range(7)])\nprint(list(zip('abcdefg', cycle('xy'))))\nrows = [[1], [2]]\nc = cycle(rows)\na = next(c); next(c); b = next(c)\na.append(5)\nprint(b, a is b)\n"),
    ('1\n', "from itertools import cycle\nn = int(input())\ntry:\n    cycle(n)\nexcept TypeError as error:\n    print(error)\ndef check(v):\n    if n and v == 2:\n        raise ValueError('boom')\n    return v\nc = cycle(map(check, [1, 2]))\ntry:\n    print(next(c), next(c), next(c))\nexcept ValueError as error:\n    print('caught', error)\nprint(next(c), next(c))\nprint(isinstance(c, cycle))\n"),
    ('0\n', "from itertools import cycle\nn = int(input())\ntry:\n    cycle(n)\nexcept TypeError as error:\n    print(error)\ndef check(v):\n    if n and v == 2:\n        raise ValueError('boom')\n    return v\nc = cycle(map(check, [1, 2]))\ntry:\n    print(next(c), next(c), next(c))\nexcept ValueError as error:\n    print('caught', error)\nprint(next(c), next(c))\nprint(isinstance(c, cycle))\n"),
)


class ItertoolsCycle(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer='i64'))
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
