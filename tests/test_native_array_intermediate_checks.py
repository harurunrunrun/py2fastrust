"""array item conversion performs CPython's C long, intermediate and element range checks in order."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


PROGRAMS = {'bigint': "from array import array\nvalues = [128, 256, -129, -1, 32768, 65536, -32769, 2147483648, 4294967296, -2147483649, 9223372036854775808, 18446744073709551616, -9223372036854775809]\nfor v in values:\n    try:\n        array('b').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('b', v, r)\nfor v in values:\n    try:\n        array('B').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('B', v, r)\nfor v in values:\n    try:\n        array('h').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('h', v, r)\nfor v in values:\n    try:\n        array('H').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('H', v, r)\nfor v in values:\n    try:\n        array('i').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('i', v, r)\nfor v in values:\n    try:\n        array('I').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('I', v, r)\nfor v in values:\n    try:\n        array('l').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('l', v, r)\nfor v in values:\n    try:\n        array('L').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('L', v, r)\nfor v in values:\n    try:\n        array('q').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('q', v, r)\nfor v in values:\n    try:\n        array('Q').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('Q', v, r)\n",
            'i64': "from array import array\nvalues = [128, 256, -129, -1, 32768, 65536, -32769, 2147483648, 4294967296, -2147483649]\nfor v in values:\n    try:\n        array('b').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('b', v, r)\nfor v in values:\n    try:\n        array('B').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('B', v, r)\nfor v in values:\n    try:\n        array('h').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('h', v, r)\nfor v in values:\n    try:\n        array('H').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('H', v, r)\nfor v in values:\n    try:\n        array('i').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('i', v, r)\nfor v in values:\n    try:\n        array('I').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('I', v, r)\nfor v in values:\n    try:\n        array('l').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('l', v, r)\nfor v in values:\n    try:\n        array('L').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('L', v, r)\nfor v in values:\n    try:\n        array('q').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('q', v, r)\nfor v in values:\n    try:\n        array('Q').append(v)\n        r = 'ok'\n    except OverflowError as e:\n        r = str(e)\n    print('Q', v, r)\n"}


class ArrayIntermediateChecks(unittest.TestCase):
    def test_modes(self):
        for integer, program in PROGRAMS.items():
            with self.subTest(integer=integer):self.check(integer, program)

    def check(self, integer, PROGRAM):
        result = transpile(PROGRAM, TranspileOptions(license='none', arithmetic='python', integer=integer))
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


if __name__ == '__main__':
    unittest.main()
