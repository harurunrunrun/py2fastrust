"""Indexing a readonly list parameter on the frame path uses the argument
handle in place; reads, stores and errors match CPython."""
import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from tests import test_native_classes as _classes


BUTTERFLY = 'class Mod:\n    def __init__(self, v):\n        self.v = v % 97\n    def __add__(self, other):\n        return Mod(self.v + other.v)\n    def __mul__(self, other):\n        return Mod(self.v * other.v)\ndef butterfly(a, w):\n    n = len(a)\n    h = n // 2\n    for i in range(h):\n        left = a[i]\n        right = a[i + h] * w\n        a[i] = left + right\n        a[i + h] = left + right * Mod(96)\n    a[-1] = a[0] * a[-1]\n    return a[0].v\ndef total(values, k):\n    s = 0\n    for i in range(len(values)):\n        values[i] = values[i] * k + values[-i - 1]\n        s += values[i]\n    return s\nitems = [Mod(i * 7 + 3) for i in range(8)]\nprint(butterfly(items, Mod(5)), [x.v for x in items])\nnumbers = list(range(6))\nprint(total(numbers, 3), numbers)\nprint(butterfly([Mod(1)], Mod(2)))\n'

ALIASED = 'class Mod:\n    def __init__(self, v):\n        self.v = v % 97\n    def __add__(self, other):\n        return Mod(self.v + other.v)\n    def __mul__(self, other):\n        return Mod(self.v * other.v)\ndef butterfly(a, w):\n    n = len(a)\n    h = n // 2\n    for i in range(h):\n        left = a[i]\n        right = a[i + h] * w\n        a[i] = left + right\n        a[i + h] = left + right * Mod(96)\n    a[-1] = a[0] * a[-1]\n    return a[0].v\ndef total(values, k):\n    s = 0\n    for i in range(len(values)):\n        values[i] = values[i] * k + values[-i - 1]\n        s += values[i]\n    return s\nitems = [Mod(i * 7 + 3) for i in range(8)]\nprint(butterfly(items, Mod(5)), [x.v for x in items])\nnumbers = list(range(6))\nview = numbers\nprint(total(numbers, 3), numbers, view is numbers)\nprint(butterfly([Mod(1)], Mod(2)))\n'

EMPTY = 'class Mod:\n    def __init__(self, v):\n        self.v = v % 97\n    def __add__(self, other):\n        return Mod(self.v + other.v)\n    def __mul__(self, other):\n        return Mod(self.v * other.v)\ndef butterfly(a, w):\n    n = len(a)\n    h = n // 2\n    for i in range(h):\n        left = a[i]\n        right = a[i + h] * w\n        a[i] = left + right\n        a[i + h] = left + right * Mod(96)\n    a[-1] = a[0] * a[-1]\n    return a[0].v\ndef total(values, k):\n    s = 0\n    for i in range(len(values)):\n        values[i] = values[i] * k + values[-i - 1]\n        s += values[i]\n    return s\nitems = [Mod(i * 7 + 3) for i in range(8)]\nprint(butterfly(items, Mod(5)), [x.v for x in items])\nnumbers = list(range(6))\nprint(total(numbers, 3), numbers)\nprint(butterfly([Mod(1)], Mod(2)))\nprint(total([], 2))\nbutterfly([], Mod(1))\n'


class ReadonlyListParameterIndexing(unittest.TestCase):
    def test_indexing_uses_the_argument_handle(self):
        for mode in ('i64', 'i128'):
            with self.subTest(mode=mode):
                result = transpile(BUTTERFLY, TranspileOptions(integer=mode, license='none'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('class_list_get(&class_argument_', result.rust_source)
                self.assertIn('class_list_set(&class_argument_', result.rust_source)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ReadonlyListParameterExecution(unittest.TestCase):
    compile = _classes.NativeClassTests.compile
    compare = _classes.NativeClassTests.compare

    def test_programs_match_cpython(self):
        for source in (BUTTERFLY, ALIASED, EMPTY):
            with self.subTest(source=source.splitlines()[-1]):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
