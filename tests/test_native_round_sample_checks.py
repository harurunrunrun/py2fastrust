"""round(float, ndigits) index errors; Random.sample length overflow and float sample sizes."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'for d in (0.5, "2", None, 1):\n    try:\n        print(round(1.25, d))\n    except TypeError as exc:\n        print(str(exc))\n'),
    ('i64', '5\n', 'from random import Random\nrng = Random(913)\nstop = int(input())\ntry:\n    print(rng.sample(range(-9223372036854775808, stop), 1))\nexcept OverflowError as error:\n    print(str(error))\nprint(rng.getrandbits(12))\n'),
    ('i64', '', 'from random import Random\nrng = Random(0)\ntry:\n    print(rng.sample([1], 2.0))\nexcept (TypeError, ValueError) as error:\n    print(str(error))\n'),
    ('i64', '', 'from random import Random\nrng = Random(0)\ntry:\n    print(rng.sample([1, 2, 3], 2.0))\nexcept (TypeError, ValueError) as error:\n    print(str(error))\n'),
    ('i64', '', 'from random import Random\nrng = Random(4)\nfor k in (2.0, -1.0, 9.5):\n    try:\n        print(rng.sample(range(5), k))\n    except (TypeError, ValueError) as error:\n        print(str(error))\nprint(rng.random())\n'),
    ('bigint', '', 'from random import Random\nrng = Random(4)\nfor k in (2.0, -1.0, 9.5):\n    try:\n        print(rng.sample(range(5), k))\n    except (TypeError, ValueError) as error:\n        print(str(error))\nprint(rng.random())\n'),
)


class RoundSampleChecks(unittest.TestCase):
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
