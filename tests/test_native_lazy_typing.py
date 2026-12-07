"""PEP 695 generics and type statements whose names appear only in lazy annotations."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAM = 'type Score = int\ntype Pair[T] = tuple[T, T]\n\ndef choose[T](score: T) -> T:\n    return score\n\ndef best[K: (int, str)](items: list[K]) -> K:\n    local: Score = 0\n    return max(items)\n\ndef score(x: Score) -> Score:\n    type Local = list[int]\n    values: Local = [x]\n    return values[0] + 1\n\nprint(choose(4), score(3), best([3, 9, 2]))\n'

# Type parameters or aliases read at run time need TypeVar/TypeAliasType objects.
RUNTIME_READS = (
    'def f[T](x: T) -> T:\n    print(T)\n    return x\nf(1)\n',
    'type Score = int\nprint(Score)\n',
)


class LazyTyping(unittest.TestCase):
    def test_annotations_only(self):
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

    def test_runtime_reads_are_rejected(self):
        for program in RUNTIME_READS:
            with self.subTest(program=program):
                self.assertFalse(transpile(program, TranspileOptions(license='none')).success)


if __name__ == '__main__':
    unittest.main()
