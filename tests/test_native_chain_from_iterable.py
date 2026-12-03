"""itertools.chain.from_iterable flattens lazily; sys.stderr writes reach the error stream."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


FROM_ITERABLE = '''import sys
from itertools import chain
def main():
    rows = [[1, 2], [], [3]]
    print(list(chain.from_iterable(rows)))
    it = chain.from_iterable([range(2), [9]])
    print(next(it), list(it))
    print(sum(chain.from_iterable([[i] * i for i in range(4)])))
    sys.stderr.write("err\\n")
    sys.stderr.flush()
    a = []
    a[0:0] = []
    print(a)
main()
'''


class ChainFromIterableAndStderr(unittest.TestCase):
    def compare(self, source):
        result = transpile(source, TranspileOptions(license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=60)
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
        self.assertEqual(actual.stderr, expected.stderr)
        self.assertEqual(actual.returncode, expected.returncode, actual.stderr)

    def test_lazy_flattening_and_error_stream(self):
        self.compare(FROM_ITERABLE)


if __name__ == '__main__':
    unittest.main()
