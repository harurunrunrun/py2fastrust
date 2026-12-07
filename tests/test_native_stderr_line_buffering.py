"""stderr is line buffered: nested str() output and failed conversions interleave as in CPython."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'import sys\n\nclass Entry:\n    def __str__(self):\n        print("inside", file=sys.stderr)\n        return "score"\n\nclass Bad:\n    def __str__(self):\n        raise ValueError("bad")\n\nprint("update", Entry(), file=sys.stderr)\ntry:\n    print("before", Bad(), file=sys.stderr)\nexcept ValueError:\n    pass\nsys.stderr.write("partial ")\nsys.stderr.write("line\\n")\nprint("out", 1)\nprint("tail", file=sys.stderr, end="")\n'

# An uncaught error after partial stderr output: the partial line precedes the traceback.
FAILING = "import sys\nsys.stderr.write('pending ')\nprint('x', 1 // int(input()), file=sys.stderr)\n"


class StderrLineBuffering(unittest.TestCase):
    def run_program(self, program, data=''):
        result = transpile(program, TranspileOptions(license='none', arithmetic='python', integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', program], input=data, capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], input=data, capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        return expected, actual

    def test_interleaving(self):
        expected, actual = self.run_program(PROGRAM)
        self.assertEqual((actual.stdout, actual.stderr), (expected.stdout, expected.stderr))

    def test_partial_line_before_traceback(self):
        expected, actual = self.run_program(FAILING, '0\n')
        self.assertEqual(actual.returncode, expected.returncode)
        self.assertTrue(actual.stderr.startswith('pending Traceback'), actual.stderr)
        self.assertEqual(actual.stderr.strip().splitlines()[-1], expected.stderr.strip().splitlines()[-1])


if __name__ == '__main__':
    unittest.main()
