"""CPython's available frozen module specs precede target source paths."""
from importlib.machinery import FrozenImporter
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile
from py2fastrust.frontend import build_program

from test_builtin_module_precedence import compare_native_files


OS_FILES = {
    'main.py': "import os\nprint(os.write(1, b'route\\n'))\n",
    'os.py': 'def write(descriptor, data):\n    return 99\n',
}


class FrozenModulePrecedenceTests(unittest.TestCase):
    @unittest.skipUnless(FrozenImporter.find_spec('os'), 'requires a CPython build with frozen os enabled')
    def test_reported_os_source_preserves_frozen_precedence(self):
        compare_native_files(self, OS_FILES)

    def test_frozen_native_modules_do_not_parse_shadow_sources(self):
        with tempfile.TemporaryDirectory(prefix='pytors-frozen-candidates-') as directory:
            root = Path(directory)
            for name in ('os', 'io', 'abc'):
                if FrozenImporter.find_spec(name) is None:
                    continue
                with self.subTest(name=name):
                    (root / (name + '.py')).write_text('def invalid(\n')
                    program = build_program('import ' + name, str(root / 'main.py'))
                    self.assertEqual(program.module(name).origin, 'builtin')
                    self.assertNotIn(name, {unit.name for unit in program.units})

    @unittest.skipUnless(FrozenImporter.find_spec('stat'), 'requires a CPython build with frozen stat enabled')
    def test_unsupported_frozen_module_keeps_a_positioned_diagnostic(self):
        with tempfile.TemporaryDirectory(prefix='pytors-frozen-unsupported-') as directory:
            root = Path(directory)
            (root / 'stat.py').write_text('value = 99\n')
            main = root / 'main.py'
            result = transpile('\nimport stat\n', TranspileOptions(filename=str(main)))
            self.assertFalse(result.success)
            diagnostic, = result.diagnostics
            self.assertEqual((diagnostic.code, diagnostic.filename, diagnostic.line), ('E003', str(main), 2))
            self.assertIn("'stat' resolves to a frozen CPython module without a native adapter", diagnostic.message)

    def test_disabling_frozen_modules_restores_local_source_priority(self):
        with tempfile.TemporaryDirectory(prefix='pytors-frozen-off-') as directory:
            root = Path(directory)
            for name, source in OS_FILES.items():
                (root / name).write_text(source)
            main = root / 'main.py'
            options = [sys.executable, '-X', 'frozen_modules=off', '-S']
            expected = subprocess.run([*options, str(main)], cwd=root, capture_output=True,
                                      text=True, timeout=15, check=True)
            self.assertEqual(expected.stdout, '99\n')
            script = ('import sys\n'
                      'from pathlib import Path\n'
                      'from py2fastrust.frontend import build_program\n'
                      'main = Path(sys.argv[1])\n'
                      'print(build_program(main.read_text(), str(main)).module("os").origin)\n')
            actual = subprocess.run([*options, '-c', script, str(main)],
                                    cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                    text=True, timeout=15, check=True)
            self.assertEqual(actual.stdout, 'user\n')
