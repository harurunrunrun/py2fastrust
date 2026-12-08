"""math.fma/frexp/ldexp/modf and CPython's Lanczos gamma/lgamma; int_bool slots narrowed into wider unions."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '3\n', "import math\nfrom math import fma, frexp, ldexp, modf\nn = int(input())\nxs = [0.0, -0.0, 1.5, -2.0, n * 0.1, 1e-310, 5e-324, 1.7976931348623157e308, float('inf'), float('-inf'), float('nan'), 3, True]\nfor x in xs:\n    print(repr(x), frexp(x), modf(x))\nfor e in [0, 1, -1, 1023, 1024, -1074, -1075, -1080, 2000, -2000, n * 10**12, -n * 10**12]:\n    for x in [1.0, -1.5, 0.75, 1e-310, 3]:\n        try:\n            print(e, repr(x), ldexp(x, e))\n        except OverflowError as error:\n            print(e, repr(x), 'overflow', str(error))\nprint(fma(0.1, 10, -1.0), math.fma(2, 3, 4), fma(1e308, 10, 0) if False else 0)\nfor args in [(1e308, 10.0, 0.0), (float('inf'), 0.0, 1.0), (float('nan'), 1.0, 1.0), (float('inf'), 1.0, float('-inf')), (1.0, 1.0, float('inf'))]:\n    try:\n        print(fma(args[0], args[1], args[2]))\n    except ValueError as error:\n        print('value', str(error))\n    except OverflowError as error:\n        print('error', str(error))\ntry:\n    ldexp(1.0, 2.5)\nexcept TypeError as error:\n    print('type', str(error))\nmixed = 2.5 if n > 5 else n\ntry:\n    print(ldexp(1.0, mixed))\nexcept TypeError as error:\n    print('type', str(error))\n"),
    ('bigint', '7\n', "import math\nfrom math import fma, frexp, ldexp, modf\nn = int(input())\nxs = [0.0, -0.0, 1.5, -2.0, n * 0.1, 1e-310, 5e-324, 1.7976931348623157e308, float('inf'), float('-inf'), float('nan'), 3, True]\nfor x in xs:\n    print(repr(x), frexp(x), modf(x))\nfor e in [0, 1, -1, 1023, 1024, -1074, -1075, -1080, 2000, -2000, n * 10**12, -n * 10**12]:\n    for x in [1.0, -1.5, 0.75, 1e-310, 3]:\n        try:\n            print(e, repr(x), ldexp(x, e))\n        except OverflowError as error:\n            print(e, repr(x), 'overflow', str(error))\nprint(fma(0.1, 10, -1.0), math.fma(2, 3, 4), fma(1e308, 10, 0) if False else 0)\nfor args in [(1e308, 10.0, 0.0), (float('inf'), 0.0, 1.0), (float('nan'), 1.0, 1.0), (float('inf'), 1.0, float('-inf')), (1.0, 1.0, float('inf'))]:\n    try:\n        print(fma(args[0], args[1], args[2]))\n    except ValueError as error:\n        print('value', str(error))\n    except OverflowError as error:\n        print('error', str(error))\ntry:\n    ldexp(1.0, 2.5)\nexcept TypeError as error:\n    print('type', str(error))\nmixed = 2.5 if n > 5 else n\ntry:\n    print(ldexp(1.0, mixed))\nexcept TypeError as error:\n    print('type', str(error))\n"),
    ('bigint', '4\n', "from math import ldexp, frexp, modf, fma\nn = int(input())\nbig = int('1' + '0' * (n * 100))\nfor e in [big, -big]:\n    try:\n        print(ldexp(1.5, e))\n    except OverflowError as error:\n        print('overflow', str(error))\nprint(ldexp(0.0, big), ldexp(float('inf'), -big))\ntry:\n    print(frexp(big))\nexcept OverflowError as error:\n    print('overflow', str(error))\ntry:\n    print(fma(big, 1, 1))\nexcept OverflowError as error:\n    print('overflow', str(error))\nprint(modf(big // big * 7), frexp(int('1' + '0' * 20)))\n"),
    ('i64', '3\n', "import math\nfrom math import gamma, lgamma\nn = int(input())\nxs = [0.0, -0.0, -1.0, -2.5, 0.5, 1e-30, -1e-30, 171.7, 172.0, -200.5, -1e300, float('inf'), float('-inf'), float('nan'), 5.0, 23.0, 24.0, n * 0.37, -n * 1.37, 141.3, -141.3, 3, 1e-310, 2.0, 1.0, 100.25, -170.5, -180.5, 0.001]\nfor x in xs:\n    for f in (gamma, lgamma):\n        try:\n            print(repr(x), repr(f(x)))\n        except ValueError as error:\n            print(repr(x), 'value', str(error))\n        except OverflowError as error:\n            print(repr(x), 'overflow', str(error))\ntotal = 0.0\nfor i in range(1, 20000):\n    x = (i - 10000) * 0.0173 * n\n    if x != math.floor(x):\n        total += math.lgamma(x)\n        if abs(x) < 170:\n            total += math.gamma(x) * 1e-30\nprint(repr(total))\n"),
    ('bigint', '7\n', "import math\nfrom math import gamma, lgamma\nn = int(input())\nxs = [0.0, -0.0, -1.0, -2.5, 0.5, 1e-30, -1e-30, 171.7, 172.0, -200.5, -1e300, float('inf'), float('-inf'), float('nan'), 5.0, 23.0, 24.0, n * 0.37, -n * 1.37, 141.3, -141.3, 3, 1e-310, 2.0, 1.0, 100.25, -170.5, -180.5, 0.001]\nfor x in xs:\n    for f in (gamma, lgamma):\n        try:\n            print(repr(x), repr(f(x)))\n        except ValueError as error:\n            print(repr(x), 'value', str(error))\n        except OverflowError as error:\n            print(repr(x), 'overflow', str(error))\ntotal = 0.0\nfor i in range(1, 20000):\n    x = (i - 10000) * 0.0173 * n\n    if x != math.floor(x):\n        total += math.lgamma(x)\n        if abs(x) < 170:\n            total += math.gamma(x) * 1e-30\nprint(repr(total))\n"),
    ('i64', '3\n', 'n = int(input())\nxs = [0.0, n * 0.1, 3, True]\nfor x in xs:\n    print(repr(x))\nfor e in [0, 1]:\n    for x in [1.0, 3]:\n        print(e, repr(x))\n'),
)


class MathFloatParts(unittest.TestCase):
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
