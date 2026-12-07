"""array item assignment overflow errors carry CPython's per-type messages."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


LIMITS = (("b", -128, 127), ("B", 0, 255), ("h", -32768, 32767), ("H", 0, 65535),
          ("i", -2147483648, 2147483647), ("I", 0, 4294967295))

# The typecode is a literal at each construction, as the native layout requires.
PROGRAM = "from array import array\n" + "".join(
    f"for value in ({high + 1}, {low - 1}, {high}):\n"
    f"    data = array({code!r}, [0])\n"
    f"    try:\n"
    f"        data[0] = value\n"
    f"        print({code!r}, 'stored', data[0])\n"
    f"    except OverflowError as exc:\n"
    f"        print({code!r}, str(exc))\n"
    for code, low, high in LIMITS)


class ArrayOverflowMessages(unittest.TestCase):
    def test_i64(self):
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
