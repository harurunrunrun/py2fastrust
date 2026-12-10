"""Compare entry and imported module spec presence with CPython."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeModuleSpecTests(unittest.TestCase):
    def compare(self, modules, source):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, text in modules.items():
                (root / (name + '.py')).write_text(text)
            entry = root / 'solver.py'
            entry.write_text(source)
            python = subprocess.run([sys.executable, str(entry)], capture_output=True, text=True, check=True)
            for integer in ('i64', 'i128', 'bigint'):
                with self.subTest(integer=integer):
                    result = transpile(source, TranspileOptions(filename=str(entry), integer=integer, license='none'))
                    self.assertTrue(result.success, result.diagnostics)
                    rust, binary = root / 'main.rs', root / 'main'
                    rust.write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-Dwarnings', '-O', str(rust), '-o', str(binary)],
                                           capture_output=True, text=True, timeout=120)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20)
                    self.assertEqual((actual.stdout, actual.stderr, actual.returncode),
                                     (python.stdout, python.stderr, python.returncode))

    def test_entry_and_local_shadow(self):
        self.compare({}, '''print(__spec__ is None, bool(__spec__))
def local():
    __spec__ = 17
    return __spec__
print(local())
''')

    def test_linked_module_presence_and_aliases(self):
        self.compare({'scoring': '''def loaded():
    return __spec__ is not None

def retained():
    return __spec__
''', 'other': ''}, '''import scoring
import other
from scoring import __spec__ as imported_spec
print(scoring.loaded(), bool(scoring.__spec__))
print(imported_spec is scoring.retained(), imported_spec is scoring.__spec__)
print(other.__spec__ is imported_spec, imported_spec is __spec__)
''')
