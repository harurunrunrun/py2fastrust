"""bytearray concatenation with bytes|bytearray, extended-slice deletion, and full tuple slices keep identity."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAMS = ("def merge(frozen):\n    suffix = b'A' if frozen else bytearray(b'B')\n    try:\n        return bytearray(b'X') + suffix\n    except TypeError as error:\n        print(str(error))\n        return bytearray()\nprint(merge(True), merge(False))\n",
            "def merge(frozen):\n    front = bytearray(b'X')\n    alias = front\n    suffix = b'A' if frozen else bytearray(b'B')\n    try:\n        front += suffix\n    except TypeError as error:\n        print(str(error))\n    return front, alias\nprint(merge(True), merge(False))\n",
            "data = bytearray(b'ABCDE')\ndata[::2] = b''\nprint(data)\nd2 = bytearray(b'0123456789')\nd2[::-3] = bytearray()\nprint(d2)\nd3 = bytearray(b'abc')\nd3[5::2] = b''\nprint(d3)\ntry:\n    d3[::2] = b'xyz'\nexcept ValueError as e:\n    print(e)\n",
            'a = tuple(int(v) for v in "1 2 3".split())\nb = a\nprint(a[:] is a, a[::1] is a, b is a, a[1:] is a, a[0:3] is a, a[:5] is a, a[::-1], a[:], a[1:])\n')


class BufferAndTupleSlices(unittest.TestCase):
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
