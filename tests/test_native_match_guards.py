"""match guards are truth tests: short-circuit operands of any truth-testable kind."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'from collections import deque\n\nqueue = deque([2])\nmatch queue[0]:\n    case 2 if queue and queue[0] < 3:\n        print(1)\nempty = deque()\nfor value in (2, 5):\n    match value:\n        case 2 if empty or queue[0] == 2:\n            print("two", len(empty))\n        case _ if not empty and queue:\n            print("other")\n        case _:\n            print("fallback")\n'


class MatchGuards(unittest.TestCase):
    def test_deque_operands(self):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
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
