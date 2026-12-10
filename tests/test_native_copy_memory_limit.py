"""Copying native list backing storage exposes allocation failure to Python."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from py2fastrust import TranspileOptions, transpile


SOURCE = '''from copy import deepcopy
scores = [1] * 6_000_000
try:
    backup = deepcopy(scores)
except MemoryError:
    print("not enough memory")
else:
    backup[-1] = 0
    print(scores[-1], backup[-1])
'''


@unittest.skipUnless(sys.platform.startswith('linux'), 'requires Linux address-space limits')
class CopyMemoryLimitTests(unittest.TestCase):
    def test_deepcopy_remains_catchable_and_preserves_source(self):
        import resource

        def limited(command, limit):
            def restrict():
                resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
                resource.setrlimit(resource.RLIMIT_AS, (limit * 1024, limit * 1024))
            return subprocess.run(command, capture_output=True, text=True, preexec_fn=restrict,
                                  timeout=30, env={**os.environ, 'PYTHONPATH': ''})

        with TemporaryDirectory(prefix='pytors-copy-limit-') as directory:
            root = Path(directory)
            python, rust, binary = root/'main.py', root/'main.rs', root/'main'
            python.write_text(SOURCE)
            result = transpile(SOURCE, TranspileOptions(integer='i64', filename=str(python), license='none'))
            self.assertTrue(result.success, result.diagnostics)
            self.assertEqual(result.backend, 'native')
            rust.write_text(result.rust_source)
            build = subprocess.run(['rustc', '--edition=2021', '-O', '-D', 'warnings', str(rust), '-o', str(binary)],
                                   capture_output=True, text=True, timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            for limit in (86 * 1024, 129024, 132096, 155648):
                with self.subTest(limit=limit):
                    expected = limited([sys.executable, '-I', '-S', str(python)], limit)
                    actual = limited([str(binary)], limit)
                    self.assertEqual((expected.returncode, expected.stderr), (0, ''))
                    self.assertEqual((actual.returncode, actual.stderr), (0, ''))
                    if limit in (86 * 1024, 155648):
                        self.assertEqual(actual.stdout, expected.stdout)
                    else:
                        # The native container and CPython's list use different
                        # amounts of memory. Either legal outcome can occur.
                        self.assertIn(actual.stdout, ('not enough memory\n', '1 0\n'))
