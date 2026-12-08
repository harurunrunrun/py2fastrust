"""bytes padding, affix removal and translate(None, delete); os.write with bytearray buffers."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '@N.W..E;\n', "import sys\nlabel = sys.stdin.buffer.readline().strip()\nprint(label.center(8, b'.'), label.ljust(5), label.rjust(6, b'*'), label.zfill(7), b'-5'.zfill(4))\nprint(label.removeprefix(b'@'), label.removesuffix(b';'), label.translate(None, b'.'))\n"),
    ('bigint', '@N.W..E;\n', "import sys\nlabel = sys.stdin.buffer.readline().strip()\nprint(label.center(12, b'.'), label.center(11), label.ljust(13), label.rjust(14, b'*'), label.zfill(11), b'-5'.zfill(4), b'+'.zfill(3), label.zfill(-2))\nprint(label.removeprefix(b'@'), label.removesuffix(b';'), label.removeprefix(b'x'), label.removesuffix(b''))\nn = len(label)\ntry:\n    print(label.center(n + 3, b'ab'))\nexcept TypeError as error:\n    print(error)\ntry:\n    print(label.ljust(1 << 70))\nexcept OverflowError as error:\n    print(error)\n"),
    ('i64', '@N.W..E;\n', "import sys\nlabel = sys.stdin.buffer.readline().strip()\nprint(label.translate(None, b'.'), label.translate(None), label.translate(None, delete=b'@;'))\ntable = bytes([255 - i for i in range(256)])\nprint(label.translate(table, b'.'), label.translate(table))\ntry:\n    print(label.translate(label))\nexcept ValueError as error:\n    print(error)\n"),
    ('i64', '', 'from os import write\nprint(write(1, bytearray(b"A")))\n'),
    ('i64', '1\n', 'import os\nfrom os import write\nn = int(input())\ndata = bytearray(b"AB")\ndata.append(10)\nprint(write(1, bytearray(b"A")))\nprint(os.write(1, data))\nmixed = data if n else b"xyz\\n"\nprint(os.write(1, mixed))\n'),
    ('bigint', '0\n', 'import os\nfrom os import write\nn = int(input())\ndata = bytearray(b"AB")\ndata.append(10)\nprint(write(1, bytearray(b"A")))\nprint(os.write(1, data))\nmixed = data if n else b"xyz\\n"\nprint(os.write(1, mixed))\n'),
)


class BytesTransforms(unittest.TestCase):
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
