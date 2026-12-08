"""time.process_time and process_time_ns read the process CPU-time clock."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'import time\nfrom time import process_time_ns\nstart = time.process_time()\nstart_ns = process_time_ns()\ntotal = 0\nfor i in range(3_000_000):\n    total += i * i % 7\nused = time.process_time() - start\nprint(total, type(start).__name__, type(start_ns).__name__, used >= 0, process_time_ns() >= start_ns, start >= 0)\n'),
    ('bigint', '', 'import time\nfrom time import process_time_ns\nstart = time.process_time()\nstart_ns = process_time_ns()\ntotal = 0\nfor i in range(3_000_000):\n    total += i * i % 7\nused = time.process_time() - start\nprint(total, type(start).__name__, type(start_ns).__name__, used >= 0, process_time_ns() >= start_ns, start >= 0)\n'),
)


class ProcessTime(unittest.TestCase):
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
