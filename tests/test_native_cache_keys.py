"""functools.cache keys follow _make_key: call shape, bare int/str single arguments, int/bool and None unions."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', "from functools import cache\n\n@cache\ndef evaluate(lane, bias=0):\n    print('score')\n    return lane + bias\n\nprint(evaluate(3))\nprint(evaluate(3, 0))\nprint(evaluate(3))\n"),
    ('i64', '0\n', "from functools import cache\n\n@cache\ndef evaluate(lane):\n    print('score')\n    return 1\n\nlane = True if int(input()) == 0 else 1\nprint(evaluate(lane), evaluate(True), evaluate(1))\n"),
    ('i64', '1\n', "from functools import cache\n\n@cache\ndef evaluate(lane):\n    print('score')\n    return 1\n\nlane = True if int(input()) == 0 else 1\nprint(evaluate(lane), evaluate(True), evaluate(1))\n"),
    ('i64', '0\n', "from functools import cache\n\n@cache\ndef evaluate(key):\n    print('score')\n    return 1\n\nlane = True if int(input()) == 0 else 1\nprint(evaluate((lane,)), evaluate((True,)), evaluate((1,)))\n"),
    ('i64', '1\n', "from functools import cache\n\n@cache\ndef evaluate(key):\n    print('score')\n    return 1\n\nlane = True if int(input()) == 0 else 1\nprint(evaluate((lane,)), evaluate((True,)), evaluate((1,)))\n"),
    ('i64', '0\n', "from functools import cache\n\n@cache\ndef evaluate(key):\n    print('score')\n    return 1\n\nlane = None if int(input()) == 0 else 1\nprint(evaluate(lane), evaluate(None), evaluate(1))\n"),
    ('i64', '1\n', "from functools import cache\n\n@cache\ndef evaluate(key):\n    print('score')\n    return 1\n\nlane = None if int(input()) == 0 else 1\nprint(evaluate(lane), evaluate(None), evaluate(1))\n"),
    ('i64', '30\n', "from functools import cache, lru_cache\nimport sys\nsys.setrecursionlimit(10000)\n@cache\ndef ways(n, step=1):\n    if n <= 0:\n        return 1 if n == 0 else 0\n    return ways(n - step, step) + ways(n - 2 * step, step)\n@lru_cache(maxsize=None)\ndef label(name, times=2):\n    print('compute', name, times)\n    return name * times\nn = int(input())\nprint(ways(n), ways(n, 1), ways(step=1, n=n), ways(n=n))\nprint(label('ab'), label('ab', 2), label('ab', times=2), label(name='ab'), label('ab'))\nprint(ways.cache_info().currsize > 0, label.cache_info().hits, label.cache_info().misses)\n@cache\ndef flag(x):\n    print('flag', x)\n    return 0\nprint(flag(True), flag(1), flag(True), flag('1'), flag(None), flag(None))\n"),
    ('bigint', '90\n', "from functools import cache, lru_cache\nimport sys\nsys.setrecursionlimit(10000)\n@cache\ndef ways(n, step=1):\n    if n <= 0:\n        return 1 if n == 0 else 0\n    return ways(n - step, step) + ways(n - 2 * step, step)\n@lru_cache(maxsize=None)\ndef label(name, times=2):\n    print('compute', name, times)\n    return name * times\nn = int(input())\nprint(ways(n), ways(n, 1), ways(step=1, n=n), ways(n=n))\nprint(label('ab'), label('ab', 2), label('ab', times=2), label(name='ab'), label('ab'))\nprint(ways.cache_info().currsize > 0, label.cache_info().hits, label.cache_info().misses)\n@cache\ndef flag(x):\n    print('flag', x)\n    return 0\nprint(flag(True), flag(1), flag(True), flag('1'), flag(None), flag(None))\n"),
)


class CacheKeys(unittest.TestCase):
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
