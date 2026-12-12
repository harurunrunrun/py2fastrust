"""sys.stdout/sys.stderr.writelines write each item through write() (#592)."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_native_class_iterators as execution
from py2fastrust import TranspileOptions, transpile

CASES = {
    'list': 'import sys\nsys.stdout.writelines(["1\\n", "2\\n"])\n',
    'sources': ('import sys\nprint("a")\nr = sys.stdout.writelines(("x", "y\\n"))\nprint(r)\n'
                'sys.stdout.writelines(str(i) + "\\n" for i in range(3))\n'
                'sys.stdout.writelines(map(str, [4, 5]))\nsys.stdout.writelines([])\nprint()\n'
                'pairs = [(1, 2), (3, 4)]\nsys.stdout.writelines(f"{a} {b}\\n" for a, b in pairs)\n'),
    'bad_item': 'import sys\nsys.stdout.writelines(["a", 3, "b"])\n',
    'not_iterable': 'import sys\nprint("before")\nsys.stdout.writelines(5)\n',
    'arity': 'import sys\nprint("before")\nsys.stdout.writelines()\n',
}


class NativeStreamWritelinesTests(unittest.TestCase):
    cases = CASES
    check = execution.IteratorExecutionTests.check

    def test_writelines_matches_cpython(self):
        for name in CASES:
            with self.subTest(name=name):self.check(name)


    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_stderr_writelines(self):
        source = 'import sys\nprint("out")\nsys.stderr.writelines(["e1\\n", "e2\\n"])\n'
        result = transpile(source, TranspileOptions(integer='i64', arithmetic='python', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        with tempfile.TemporaryDirectory(prefix='pytors-writelines-') as directory:
            path = Path(directory) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            actual = subprocess.run([str(path.with_suffix(''))], capture_output=True, text=True, timeout=30)
        expected = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=30)
        self.assertEqual((actual.returncode, actual.stdout, actual.stderr),
                         (expected.returncode, expected.stdout, expected.stderr))


if __name__ == '__main__':unittest.main()
