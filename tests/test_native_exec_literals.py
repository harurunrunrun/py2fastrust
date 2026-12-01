"""exec of a string literal at module scope runs that code in the module
globals as a "<string>" module code object; output, names and tracebacks
match CPython."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from py2fastrust import TranspileOptions, transpile
from py2fastrust.frontend import build_program


SOURCES = {'a': 'exec("print(2)")\n', 'b': 'x = 1\nexec("y = x + 1\\nprint(y)")\nprint(x, y)\nexec("def double(a):\\n    return a * 2 + x")\nprint(double(3))\nfor i in range(3):\n    exec("x = x + i\\nprint(\'loop\', i, x)")\nexec("import math\\nprint(math.gcd(12, 18))")\nprint(math.gcd(4, 6), x)\n', 'c': 'print(\'start\')\nexec("a = 1\\nb = 0\\nprint(a // b)")\n', 'd': 'def show():\n    return z\nexec("z = 41")\nprint(show() + 1)\nprint(w)\nexec("w = 2")\n', 'e': 'exec("from collections import deque\\nq = deque([1, 2])\\nq.append(3)")\nprint(list(q), len(q))\nexec("import heapq\\nh = [5, 1, 4]\\nheapq.heapify(h)")\nprint(h[0], heapq.heappop(h))\n', 'f': 'total = 0\ndef add(k):\n    global total\n    total += k\nexec("add(5)\\nadd(7)\\nprint(total)")\nexec("print(undefined_name)")\n'}


def _cpython_traceback(text):
    lines = [line for line in text.splitlines() if not line.startswith('    ')]
    return '\n'.join(re.sub(r'File ".*?([^/"]+)"', r'File "\1"', line) for line in lines)


class ExecLiteralUnits(unittest.TestCase):
    def test_module_scope_literals_become_string_units(self):
        program = build_program(SOURCES['b'], 'b.py')
        self.assertEqual(len(program.exec_units), 4)
        self.assertTrue(all(unit.filename == '<string>' for unit in program.units[1:]))

    def test_other_exec_calls_are_not_compiled(self):
        for source in ('def f():\n    exec("x = 1")\nf()\n', 'code = "x = 1"\nexec(code)\n',
                       'exec = print\nexec("x")\n', 'exec("x = (")\n'):
            with self.subTest(source=source):
                self.assertEqual(build_program(source, 'x.py').exec_units, ())


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ExecLiteralExecution(unittest.TestCase):
    def test_programs_match_cpython(self):
        with tempfile.TemporaryDirectory(prefix='pytors-exec-') as directory:
            for name, source in SOURCES.items():
                script = Path(directory) / (name + '.py')
                script.write_text(source)
                expected = subprocess.run([sys.executable, '-I', '-S', str(script)], text=True,
                                          capture_output=True, timeout=60)
                for integer in ('i64', 'bigint'):
                    with self.subTest(name=name, integer=integer):
                        result = transpile(source, TranspileOptions(integer=integer, filename=name + '.py'))
                        self.assertTrue(result.success, result.diagnostics)
                        path = Path(directory) / (name + integer + '.rs')
                        path.write_text(result.rust_source)
                        binary = path.with_suffix('')
                        build = subprocess.run(['rustc', '-O', '--edition=2021', str(path), '-o', str(binary)],
                                               capture_output=True, text=True, timeout=300)
                        self.assertEqual(build.returncode, 0, build.stderr)
                        actual = subprocess.run([str(binary)], text=True, capture_output=True, timeout=60,
                                                env={**os.environ, 'PATH': '/no-python-runtime'})
                        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout))
                        self.assertEqual(actual.stderr.strip(), _cpython_traceback(expected.stderr).strip())


if __name__ == '__main__':
    unittest.main()
