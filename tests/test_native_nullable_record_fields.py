"""Fields of a value that is None or a NamedTuple record read the record or raise AttributeError."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = '''from typing import NamedTuple


class State(NamedTuple):
    score: int
    name: str


def solve(missing):
    states = {0: State(4, "a"), 1: State(-2, "b")}
    for key in (0, 1, 2):
        previous = states.get(key)
        if previous is None or previous.score > 0:
            print("or", key)
        if previous is not None and previous.name == "b":
            print("and", key)
        flag = previous is None or previous.score < 0
        print(flag)
    absent = states.get(missing)
    print(absent.score)


solve(int(input()))
'''


class NullableRecordFields(unittest.TestCase):
    def run_case(self, data):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', PROGRAM], input=data, capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input=data, capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)
        self.assertEqual(actual.returncode, expected.returncode)
        self.assertEqual(actual.stderr.strip().splitlines()[-1:], expected.stderr.strip().splitlines()[-1:])

    def test_present_and_missing(self):
        self.run_case('1\n')
        self.run_case('7\n')


if __name__ == '__main__':
    unittest.main()
