"""except clauses name settled module aliases of builtin exception classes."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'Failure = ValueError\nMissing = LookupError\n\ntry:\n    raise ValueError("no assignment")\nexcept Failure as exc:\n    print(str(exc))\n\ndef lookup(d, k):\n    try:\n        return d[k]\n    except Missing:\n        return -1\n\nprint(lookup({1: 2}, 1), lookup({}, 3))\ntry:\n    int("x")\nexcept (Failure, TypeError) as exc:\n    print("caught", exc)\n'

# A rebound alias names a runtime-selected class: still a positioned diagnostic.
REBOUND = "Failure = ValueError\nFailure = KeyError\ntry:\n    {}[1]\nexcept Failure:\n    print(1)\n"


class ExceptionAliases(unittest.TestCase):
    def test_aliases(self):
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

    def test_rebound_alias_is_rejected(self):
        self.assertFalse(transpile(REBOUND, TranspileOptions(license='none')).success)


if __name__ == '__main__':
    unittest.main()
