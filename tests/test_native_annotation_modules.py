"""fnmatch over builtin str and collections.abc names used only in annotations."""
import random
import unittest

from test_native_exception_handlers import compare


def _fuzz_source():
    generator = random.Random(5)
    alphabet = 'ab-]![^\\*?zc&'
    patterns = [''.join(generator.choice(alphabet) for _ in range(generator.randint(0, 7))) for _ in range(150)]
    names = [''.join(generator.choice('ab-]![^\\zc&') for _ in range(generator.randint(0, 4))) for _ in range(20)]
    return ('from fnmatch import fnmatchcase\n' f'patterns={patterns!r}\nnames={names!r}\n'
            'for p in patterns:print("".join("1" if fnmatchcase(n,p) else "0" for n in names))\n')


SOURCE = r'''from fnmatch import fnmatchcase, fnmatch
import fnmatch as fm
from collections.abc import Callable, Iterable
import collections.abc
print(fnmatchcase("abc", "a?c"))
pats = ["a?c", "*c", "[a-c]b*", "[!a]*", "[]]x", "[!]]x", "[z-a]", "[!z-a]", "a[b-]", "[a-c-e]?", "*[^]", "x[", "[a\\-z]", "**", "", "[&|~]"]
names = ["abc", "Abc", "]x", "xx", "b", "-", "a-", "ab", "^", "x[", "\\", "z", "", "&", "\nb"]
for p in pats:
    print(p, "".join("1" if fnmatchcase(n, p) else "0" for n in names), fm.fnmatch("abc", p), fnmatch("ABC", p))
def apply(f: Callable[[int], int]):
    return f(2)
def total(xs: Iterable[int]) -> int:
    return sum(xs)
def size(m: collections.abc.Mapping[str, int]): return len(m)
print(apply(abs), total([1, 2]), size({"a": 1}))
'''


class NativeAnnotationModuleTests(unittest.TestCase):
    def test_fnmatch_and_annotations(self):
        compare(self, SOURCE, '', integers=('i64',))

    def test_fnmatch_patterns_match_cpython(self):
        compare(self, _fuzz_source(), '', integers=('i64',))


if __name__ == '__main__':
    unittest.main()
