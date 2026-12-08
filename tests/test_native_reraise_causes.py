"""Bare raise inside except clauses and raise ... from causes (including from None)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "try:\n    try:\n        raise IndexError('bad waypoint')\n    except IndexError:\n        raise\nexcept IndexError as error:\n    print(str(error))\n"),
    ('i64', '5\n', "n = int(input())\ndef risky(v):\n    return [1, 2][v]\ndef run(v):\n    try:\n        return risky(v)\n    except IndexError as error:\n        print('cleanup', str(error))\n        raise\n    except KeyError:\n        raise\nfor v in [1, n]:\n    try:\n        print(run(v))\n    except IndexError as error:\n        print('outer', str(error))\ntry:\n    try:\n        int('x')\n    except ValueError:\n        try:\n            raise LookupError('inner')\n        except LookupError:\n            pass\n        raise\nexcept ValueError as error:\n    print('reraised', str(error))\ntry:\n    try:\n        {}[n]\n    except KeyError:\n        try:\n            raise\n        finally:\n            print('finally')\nexcept KeyError as error:\n    print('key', repr(str(error)))\n"),
    ('bigint', '0\n', "n = int(input())\ndef risky(v):\n    return [1, 2][v]\ndef run(v):\n    try:\n        return risky(v)\n    except IndexError as error:\n        print('cleanup', str(error))\n        raise\n    except KeyError:\n        raise\nfor v in [1, n]:\n    try:\n        print(run(v))\n    except IndexError as error:\n        print('outer', str(error))\ntry:\n    try:\n        int('x')\n    except ValueError:\n        try:\n            raise LookupError('inner')\n        except LookupError:\n            pass\n        raise\nexcept ValueError as error:\n    print('reraised', str(error))\ntry:\n    try:\n        {}[n]\n    except KeyError:\n        try:\n            raise\n        finally:\n            print('finally')\nexcept KeyError as error:\n    print('key', repr(str(error)))\n"),
    ('i64', '2\n', "try:\n    raise ValueError('no route') from TypeError('bad score')\nexcept ValueError as error:\n    print(str(error))\ntry:\n    raise ValueError('no route') from None\nexcept ValueError as error:\n    print(str(error))\nn = int(input())\ndef parse(text):\n    try:\n        return int(text)\n    except ValueError:\n        raise LookupError(text) from TypeError(text)\nfor text in ['12', 'x' * n]:\n    try:\n        print(parse(text))\n    except LookupError as error:\n        print('key', str(error))\ntry:\n    raise IndexError from ValueError\nexcept IndexError as error:\n    print('class', repr(str(error)))\n"),
    ('bigint', '3\n', "try:\n    raise ValueError('no route') from TypeError('bad score')\nexcept ValueError as error:\n    print(str(error))\ntry:\n    raise ValueError('no route') from None\nexcept ValueError as error:\n    print(str(error))\nn = int(input())\ndef parse(text):\n    try:\n        return int(text)\n    except ValueError:\n        raise LookupError(text) from TypeError(text)\nfor text in ['12', 'x' * n]:\n    try:\n        print(parse(text))\n    except LookupError as error:\n        print('key', str(error))\ntry:\n    raise IndexError from ValueError\nexcept IndexError as error:\n    print('class', repr(str(error)))\n"),
)


class ReraiseCauses(unittest.TestCase):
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
