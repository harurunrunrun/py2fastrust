"""A caller's local of the same name does not replace a callee's implicit module-global read."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

CASES = [('global\n', 'text = input()\ndef read():\n    return text[0]\ndef wrapper():\n    text = "local"\n    return read()\nprint(wrapper())\n'), ('', 'route = "N"\ndef get():\n    return route\ndef solve():\n    route = "S"\n    print(get())\nsolve()\n'), ('7\n', 'value = int(input())\ndef read():\n    return value * 2\ndef wrapper():\n    value = 4\n    return read(), value\nprint(*wrapper())\n'), ('global\n', 'text = input()\ndef read():\n    return text[0]\ndef wrapper(text):\n    return read(), text\nprint(*wrapper("local"))\n')]


class ImplicitGlobalShadowing(unittest.TestCase):
    def test_cases(self):
        for index, (stdin, source) in enumerate(CASES):
            for integer in ('i64', 'i128', 'bigint'):
                with self.subTest(index=index, integer=integer):
                    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                    result = transpile(source, TranspileOptions(license='none', integer=integer))
                    self.assertTrue(result.success, result.diagnostics)
                    directory = Path(tempfile.mkdtemp())
                    try:
                        (directory / 'main.rs').write_text(result.rust_source)
                        built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory, capture_output=True, text=True, timeout=600)
                        self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                        actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                    finally:
                        shutil.rmtree(directory)
                    self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
