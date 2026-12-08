"""Length hints swallow TypeError subclasses (including source subclasses) like PyObject_LengthHint."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3\n', 'class PendingEstimate(TypeError):\n    pass\nclass Route:\n    def __iter__(self):\n        return iter([4, 1])\n    def __len__(self):\n        raise PendingEstimate("estimate deferred")\nclass Hard:\n    def __iter__(self):\n        return iter([9])\n    def __len__(self):\n        raise ValueError("bad length")\ncompleted = [int(input())]\ncompleted.extend(Route())\nprint(completed, list(Route()), sorted(Route()))\ntry:\n    print(list(Hard()))\nexcept ValueError as error:\n    print("value", str(error))\n'),
    ('bigint', '5\n', 'class PendingEstimate(TypeError):\n    pass\nclass Route:\n    def __iter__(self):\n        return iter([4, 1])\n    def __len__(self):\n        raise PendingEstimate("estimate deferred")\nclass Hard:\n    def __iter__(self):\n        return iter([9])\n    def __len__(self):\n        raise ValueError("bad length")\ncompleted = [int(input())]\ncompleted.extend(Route())\nprint(completed, list(Route()), sorted(Route()))\ntry:\n    print(list(Hard()))\nexcept ValueError as error:\n    print("value", str(error))\n'),
)


class LengthHintSubclasses(unittest.TestCase):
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
